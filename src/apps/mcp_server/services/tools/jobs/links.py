"""Tying a background job to the MCP call that queued or retried it (``McpJobLink``)."""

from apps.mcp_server.models import McpJobLink


def link_job(ctx, job, action: str) -> None:
    McpJobLink.objects.get_or_create(call=ctx.call, job=job, defaults={"action": action})


def owner_call_id(user, job) -> str | None:
    """The newest of ``user``'s own MCP calls that queued or retried ``job``, if any."""
    link = McpJobLink.objects.filter(job=job, call__actor=user).order_by("-created_at").first()
    return str(link.call_id) if link else None
