"""A download URL is a locator, never a bearer credential. Re-authorize the exact plan at download time."""

from base64 import b64encode
from uuid import UUID

from django.db import transaction
from django.http import FileResponse, Http404, HttpResponseNotAllowed, JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

from apps.core.utils.client_ip import client_ip
from apps.mcp_server.models import McpApproval, McpCallLog

from ...oauth.bearer import authenticate, challenge
from ...oauth.origins import origin_allowed
from ...oauth.urls import issuer
from ...tools.core import READ, ToolError
from ...tools.core.approvals import APPROVAL_TTL, arguments_hash
from ...tools.core.context import ToolContext
from ..framework.registry import OPERATIONS, PK, Plan, register_operation
from .exports import DOWNLOADS

INLINE_BYTES = 40_000


@transaction.atomic
def download_view(request, call_id):
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    approval = authorized_call(request, call_id)
    return render_approved(request, approval)


def authorized_call(request, call_id, *, connection=None):
    owner_id = connection.owner_id if connection is not None else request.user.pk
    candidates = McpApproval.objects.select_related("connection", "execution_call").filter(
        connection__owner_id=owner_id,
        status=McpApproval.Status.USED,
        tool="execute_admin_operation",
        execution_call_id=call_id,
        execution_call__status=McpCallLog.Status.SUCCESS,
        used_at__gt=timezone.now() - APPROVAL_TTL,
    )
    if connection is not None:
        candidates = candidates.filter(connection=connection)
    approval = candidates.first()
    if not approval or not approval.connection.is_active:
        raise Http404
    return approval


def render_approved(request, approval, *, user=None):
    arguments = approval.arguments
    name = arguments.get("operation")
    if name not in DOWNLOADS or arguments_hash(arguments) != approval.arguments_hash:
        raise Http404
    ctx = ToolContext(
        approval.connection,
        user if user is not None else request.user,
        request,
        approval.execution_call,
        checking_download=True,
    )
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


@register_operation(
    "files.read_export",
    "Read an approved export on the same OAuth connection. Large files use the authenticated download URL.",
    "mcp_server.McpCallLog",
    permission="view",
    read=True,
    fields={"execution_call_id": PK},
)
def read_export(inv):
    try:
        call_id = UUID(inv.params["execution_call_id"])
    except ValueError as exc:
        raise ToolError("Provide the execution_call_id returned by the approved export.") from exc
    approval = authorized_call(inv.ctx.request, call_id, connection=inv.ctx.connection)
    response = render_approved(inv.ctx.request, approval, user=inv.ctx.user)
    try:
        disposition = response.get("Content-Disposition", "")
        if response.status_code != 200 or not disposition.startswith("attachment"):
            raise Http404
        path = reverse("mcp_server:download", args=[call_id])
        result = {"download_url": issuer() + path, "content_type": response["Content-Type"], "disposition": disposition}
        if not response.streaming and len(response.content) <= INLINE_BYTES:
            result["content_base64"] = b64encode(response.content).decode("ascii")
    finally:
        # This response is internal to MCP. HttpResponse.close() would also
        # signal the end of the outer request and close its database connection.
        if isinstance(response, FileResponse) and response.file_to_stream is not None:
            response.file_to_stream.close()
    return Plan(result)


@require_GET
@transaction.atomic
def download_export(request, call_id):
    if not origin_allowed(request.headers.get("Origin")):
        return JsonResponse({"error": "origin_not_allowed"}, status=403)
    auth = authenticate(request)
    if auth is None:
        response = JsonResponse({"error": "invalid_token"}, status=401)
        response["WWW-Authenticate"] = challenge("invalid_token")
        return response
    connection, user = auth
    approval = authorized_call(request, call_id, connection=connection)
    response = render_approved(request, approval, user=user)
    if response.status_code != 200 or not response.get("Content-Disposition", "").startswith("attachment"):
        raise Http404
    McpCallLog.objects.create(
        connection=connection,
        actor=user,
        tool="download_admin_export",
        access=READ,
        arguments={"execution_call_id": str(call_id), "operation": approval.arguments["operation"]},
        status=McpCallLog.Status.SUCCESS,
        client_name=connection.client_name,
        request_ip=client_ip(request),
    )
    return response


download_export.rate_limit_scope = "mcp"
