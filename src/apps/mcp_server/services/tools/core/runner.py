"""Running one ``tools/call``: access, rate limit, confirmation, the tool itself in a transaction, and the audit row.

Every call gets an ``McpCallLog`` row, written before the tool runs (so a crash still leaves a trace) and finished
after it. The tool and its ``McpChange`` rows share one transaction: a failed call changes nothing.
"""

import logging
import time

from django.db import transaction

from apps.mcp_server.models import McpCallLog

from ...limits import tool_call_retry_after
from .base import PermissionDeniedError, ToolError
from .confirmation import consume_confirmation, issue_confirmation
from .context import ToolContext
from .registry import get_tool
from .results import loggable_arguments, summarize, tool_result

logger = logging.getLogger(__name__)
Status = McpCallLog.Status
Reversibility = McpCallLog.Reversibility


class UnknownToolError(LookupError):
    pass


def run_tool(*, connection, user, request, name: str, arguments: dict, client_name: str = "", client_ip=None) -> dict:
    tool = get_tool(name)
    if tool is None:
        raise UnknownToolError(name)
    arguments = dict(arguments or {})
    code = arguments.pop("confirmation_code", None)
    call = McpCallLog.objects.create(
        connection=connection,
        actor=user,
        tool=name,
        access=tool.access,
        arguments=loggable_arguments(arguments),
        status=Status.ERROR,
        client_name=(client_name or "")[:200],
        request_ip=client_ip,
    )
    started = time.monotonic()
    ctx = ToolContext(connection=connection, user=user, request=request, call=call)
    try:
        result = _run(tool, ctx, arguments, code)
    except ToolError as exc:
        status = Status.DENIED if isinstance(exc, PermissionDeniedError) else Status.ERROR
        _finish(call, started, status=status, error=str(exc))
        return tool_result(str(exc), is_error=True)
    except _RateLimited as exc:
        _finish(call, started, status=Status.RATE_LIMITED, error=str(exc))
        return tool_result(str(exc), is_error=True)
    except Exception:
        logger.exception("MCP tool %s failed", name)
        _finish(call, started, status=Status.ERROR, error="Internal error.")
        return tool_result("The tool failed with an internal error. The change was not made.", is_error=True)
    status, payload = result
    # Only the client receives the one-time confirmation code. Keep the preview in the audit log.
    summary = summarize(payload["preview"] if status == Status.CONFIRMATION_REQUIRED else payload)
    _finish(call, started, status=status, summary=summary, ctx=ctx)
    return tool_result(payload)


class _RateLimited(Exception):
    pass


def _run(tool, ctx: ToolContext, arguments: dict, code):
    if not tool.available_to(ctx.connection):
        if tool.requires_delivery:
            raise PermissionDeniedError(
                "Reconnect with full access and enable campaign sends and registration sheet sync."
            )
        raise PermissionDeniedError(
            f"This connection was granted '{ctx.connection.get_access_level_display()}' access, which does not cover "
            f"{tool.name}. Reconnect in the client and choose a wider access level on the I2G Admin consent page."
        )
    retry_after = tool_call_retry_after(ctx.connection, tool.access)
    if retry_after is not None:
        raise _RateLimited(f"Too many calls on this connection. Try again in {retry_after} seconds.")
    if tool.needs_confirmation and not code:
        preview = tool.preview(ctx, arguments)
        raw, ttl = issue_confirmation(ctx.connection, tool.name, arguments)
        return Status.CONFIRMATION_REQUIRED, {
            "status": "confirmation_required",
            "preview": preview,
            "confirmation_code": raw,
            "expires_in_seconds": ttl,
            "next_step": (
                "Nothing has changed yet. Show this preview to the user and ask them to confirm. Only after they "
                "agree, call this tool again with exactly the same arguments plus confirmation_code."
            ),
        }
    with transaction.atomic():
        if tool.needs_confirmation:
            consume_confirmation(ctx.connection, tool.name, arguments, code)
        payload = tool.handler(ctx, arguments)
    return Status.SUCCESS, payload


def _finish(call, started, *, status, summary="", error="", ctx: ToolContext | None = None):
    call.status = status
    call.result_summary = summary
    call.error_message = error[:2000]
    call.duration_ms = int((time.monotonic() - started) * 1000)
    if ctx is not None:
        call.side_effects = "\n".join(ctx.side_effects)[:2000]
        call.reversibility = _reversibility(ctx)
    call.save(
        update_fields=[
            "status",
            "result_summary",
            "error_message",
            "duration_ms",
            "side_effects",
            "reversibility",
            "updated_at",
        ]
    )


def _reversibility(ctx: ToolContext) -> str:
    if ctx.side_effects:
        return Reversibility.PARTIAL if ctx.changed else Reversibility.IRREVERSIBLE
    if not ctx.changed:
        return Reversibility.NONE
    return Reversibility.PARTIAL if ctx.partial else Reversibility.FULL
