"""Running one ``tools/call``: access, rate limits, approval, the tool itself in a transaction, and the audit row.

Every call gets an ``McpCallLog`` row, written before the tool runs (so a crash still leaves a trace) and finished
after it. The tool and its ``McpChange`` rows share one transaction: a failed call changes nothing. A destructive call
runs only after an Admin approved exactly that call in I2G Admin (``approvals``); until then it answers with the
approval request and changes nothing.
"""

import logging
import time

from django.db import transaction

from apps.mcp_server.models import McpApproval, McpCallLog

from ...limits import read_rows_retry_after, tool_call_retry_after
from . import approvals
from .arguments import check_arguments
from .base import FULL, READ, ApprovalRequired, PermissionDeniedError, ToolError
from .context import ToolContext
from .registry import get_tool
from .results import cut_hint, loggable_arguments, read_summary, summarize, tool_result

logger = logging.getLogger(__name__)
Status = McpCallLog.Status
Reversibility = McpCallLog.Reversibility
ROWS_LIMITED = (
    "This Admin's MCP connections have read their hourly share of records. Try again in {seconds} seconds; "
    "get_record and get_member still read one record at a time meanwhile. To work with more records than that, ask "
    "the user to use the export in I2G Admin: bulk exports do not go through MCP."
)


class UnknownToolError(LookupError):
    pass


def run_tool(*, connection, user, request, name: str, arguments: dict, client_name: str = "", client_ip=None) -> dict:
    tool = get_tool(name)
    if tool is None:
        raise UnknownToolError(name)
    arguments = dict(arguments or {})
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
        status, payload = _run(tool, ctx, arguments)
    except ToolError as exc:
        status = Status.DENIED if isinstance(exc, PermissionDeniedError) else Status.ERROR
        ctx.run_after_failure()
        _finish(call, started, status=status, error=str(exc))
        return tool_result(str(exc), is_error=True)
    except _RateLimited as exc:
        _finish(call, started, status=Status.RATE_LIMITED, error=str(exc))
        return tool_result(str(exc), is_error=True)
    except Exception:
        logger.exception("MCP tool %s failed", name)
        ctx.run_after_failure()
        _finish(call, started, status=Status.ERROR, error="Internal error.")
        return tool_result("The tool failed with an internal error. The change was not made.", is_error=True)
    _finish(call, started, status=status, summary=_summary(tool, status, payload), ctx=ctx)
    return tool_result(payload, hint=cut_hint(tool))


class _RateLimited(Exception):
    pass


def _run(tool, ctx: ToolContext, arguments: dict):
    connection = ctx.connection
    if not tool.available_to(connection):
        if tool.requires_delivery:
            raise PermissionDeniedError(
                "Reconnect with full access and enable campaign sends, ticket and test emails, and registration "
                "sheet sync on the I2G Admin consent page."
            )
        if tool.requires_sheet_sync:
            raise PermissionDeniedError(
                "Reconnect with full access and enable Google Sheet syncs and background job retries on the I2G "
                "Admin consent page."
            )
        raise PermissionDeniedError(
            f"This connection was granted '{connection.get_access_level_display()}' access, which does not cover "
            f"{tool.name}. Reconnect in the client and choose a wider access level on the I2G Admin consent page."
        )
    # Before the rate limit, so a misspelling is named even once the rate is spent. The refused call still counts
    # toward the rate, as every call but a rate refusal does (``limits.tool_calls``, D-13).
    check_arguments(tool, arguments)
    retry_after = tool_call_retry_after(connection, tool.access)
    if retry_after is not None:
        raise _RateLimited(f"Too many calls on this connection. Try again in {retry_after} seconds.")
    if tool.access == READ:
        return _run_read(tool, ctx, arguments)
    return _run_write(tool, ctx, arguments)


def _run_read(tool, ctx: ToolContext, arguments: dict):
    """A read; once the Admin's connections have read their hourly share of records, a read that returns records is
    refused (its result is dropped), except a read of one record (``Tool.single_record``). Reads of no records (CMS
    pages, model descriptions) still run. ``_finish`` stores the records a read returned on its log row."""
    spent = None if tool.single_record else read_rows_retry_after(ctx.connection.owner_id)
    with transaction.atomic():
        payload = tool.handler(ctx, arguments)
    if ctx.rows_read and spent is not None:
        raise _RateLimited(ROWS_LIMITED.format(seconds=spent))
    return Status.SUCCESS, payload


def _run_write(tool, ctx: ToolContext, arguments: dict):
    """A write or destructive call: it runs when it needs no approval or uses one an Admin gave for exactly it."""
    approval = approvals.find(ctx.connection, tool.name, arguments)
    approved = approval is not None and approval.status == McpApproval.Status.APPROVED
    if tool.needs_approval and not approved:
        with transaction.atomic():  # a preview may lock the rows it checks, as the call itself will
            preview = tool.preview(ctx, arguments) if tool.preview else {"arguments": loggable_arguments(arguments)}
        reasons = [tool.approval_reason or f"{tool.title}: a destructive tool."]
        payload = approvals.request(ctx, tool.name, arguments, reasons=reasons, preview=preview, existing=approval)
        return Status.APPROVAL_REQUIRED, payload
    try:
        with transaction.atomic():
            if approved:
                approvals.claim(approval, ctx.call)
                ctx.approved = True
            payload = tool.handler(ctx, arguments)
    except ApprovalRequired as exc:
        if not ctx.connection.allows(FULL):
            raise PermissionDeniedError(_needs_full_access(ctx.connection, exc.reasons, exc.guidance)) from None
        payload = approvals.request(
            ctx, tool.name, arguments, reasons=exc.reasons, preview=exc.preview, existing=approval
        )
        return Status.APPROVAL_REQUIRED, payload
    return Status.SUCCESS, payload


def _needs_full_access(connection, reasons, guidance="") -> str:
    """The refusal of a destructive call below full access. A tool's ``guidance`` (what works at this level instead)
    comes before the advice to have the change made in I2G Admin or to reconnect."""
    needs = (
        f"Nothing was changed. This change is destructive ({' '.join(reasons)}), so it needs a connection with "
        f"'{connection.AccessLevel.FULL.label}' access and an Admin's approval in I2G Admin. This connection has "
        f"'{connection.get_access_level_display()}' access"
    )
    if not guidance:
        return f"{needs}: ask the user to make the change in I2G Admin, or to reconnect with the wider level."
    return (
        f"{needs}. {guidance} To make the destructive change itself, ask the user to make it in I2G Admin, or to "
        "reconnect with the wider level."
    )


def _summary(tool, status, payload) -> str:
    """What the call log keeps of the result: an approval request as stored; a read only its shape and counts (no
    values, so what the AI read is not copied into the log); a write's result as returned."""
    if status == Status.APPROVAL_REQUIRED:
        return summarize({key: payload[key] for key in ("approval_id", "reason", "preview")})
    if tool.access == READ:
        return summarize(read_summary(payload))
    return summarize(payload)


def _finish(call, started, *, status, summary="", error="", ctx: ToolContext | None = None):
    call.status = status
    call.result_summary = summary
    call.error_message = error[:2000]
    call.duration_ms = int((time.monotonic() - started) * 1000)
    if ctx is not None:
        call.side_effects = "\n".join(ctx.side_effects)[:2000]
        call.reversibility = _reversibility(ctx)
        call.rows_read = ctx.rows_read if call.access == READ else 0  # the hourly records budget sums these
    call.save(
        update_fields=[
            "status",
            "result_summary",
            "error_message",
            "duration_ms",
            "side_effects",
            "reversibility",
            "rows_read",
            "updated_at",
        ]
    )


def _reversibility(ctx: ToolContext) -> str:
    if ctx.side_effects:
        return Reversibility.PARTIAL if ctx.changed else Reversibility.IRREVERSIBLE
    if not ctx.changed:
        return Reversibility.NONE
    return Reversibility.PARTIAL if ctx.partial else Reversibility.FULL
