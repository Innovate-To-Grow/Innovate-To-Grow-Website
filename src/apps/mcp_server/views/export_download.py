"""Deliver exactly one reviewed export to its originating OAuth connection."""

from django.db import transaction
from django.http import Http404, JsonResponse
from django.views.decorators.http import require_GET

from apps.core.utils.client_ip import client_ip

from ..models import McpCallLog
from ..services.oauth.bearer import authenticate, challenge
from ..services.oauth.origins import origin_allowed
from ..services.operations.files.download import authorized_call, render_approved
from ..services.tools.core import READ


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
