"""A download URL is a locator, never a bearer credential. Re-authorize the exact plan at download time."""

from django.db import transaction
from django.http import Http404, HttpResponseNotAllowed
from django.utils import timezone

from apps.mcp_server.models import McpApproval, McpCallLog

from ...tools.core import ToolError
from ...tools.core.approvals import APPROVAL_TTL, arguments_hash
from ...tools.core.context import ToolContext
from ..framework.registry import OPERATIONS
from .exports import DOWNLOADS


@transaction.atomic
def download_view(request, call_id):
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    approval = authorized_call(request, call_id)
    return render_approved(request, approval)


def authorized_call(request, call_id):
    approval = (
        McpApproval.objects.select_related("connection", "execution_call")
        .filter(
            connection__owner=request.user,
            status=McpApproval.Status.USED,
            tool="execute_admin_operation",
            execution_call_id=call_id,
            execution_call__status=McpCallLog.Status.SUCCESS,
            used_at__gt=timezone.now() - APPROVAL_TTL,
        )
        .first()
    )
    if not approval or not approval.connection.is_active:
        raise Http404
    return approval


def render_approved(request, approval):
    arguments = approval.arguments
    name = arguments.get("operation")
    if name not in DOWNLOADS or arguments_hash(arguments) != approval.arguments_hash:
        raise Http404
    ctx = ToolContext(approval.connection, request.user, request, approval.execution_call, checking_download=True)
    try:
        plan = OPERATIONS[name].plan(ctx, arguments.get("parameters", {}))
    except ToolError as exc:
        raise Http404 from exc
    if ctx.revision != approval.preview.get("review_revision") or not plan.download:
        raise Http404("Data has changed. Request a new export.")
    response = plan.download()
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    response["Referrer-Policy"] = "no-referrer"
    response["Content-Security-Policy"] = "sandbox; default-src 'none'"
    return response
