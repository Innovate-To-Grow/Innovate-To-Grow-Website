"""The "Roll back this call" page of one MCP call.

GET shows what the rollback would do to each row (no values) and any later edits it would overwrite; only the POST
(CSRF-checked) rolls back. With conflicts the POST changes nothing unless "Overwrite later changes" is ticked.
"""

from django.contrib import messages
from django.http import Http404, HttpResponseNotAllowed, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse

from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.audit.conflicts import find_conflicts
from apps.mcp_server.services.audit.display import rollback_plan
from apps.mcp_server.services.audit.rollback import RollbackError, open_changes, rollback_call

TEMPLATE = "admin/mcp_server/rollback.html"


def _preview(call):
    if not call.can_roll_back:
        return [], [], None
    changes = open_changes(call)
    try:
        return rollback_plan(changes), find_conflicts(changes), None
    except RollbackError as exc:
        return [], [], str(exc)


def _perform(request, call, change_url):
    force = request.POST.get("force") == "on"
    try:
        result = rollback_call(call, actor=request.user, force=force)
    except RollbackError as exc:
        messages.error(request, f"Not rolled back: {exc}")
        return HttpResponseRedirect(change_url)
    if not result["rolled_back"]:
        messages.warning(
            request,
            f"Not rolled back: {len(result['conflicts'])} row(s) changed since the call. "
            "Tick “Overwrite later changes” to roll back anyway.",
        )
        return HttpResponseRedirect(request.path)
    messages.success(request, f"Rolled back {call.tool}: {len(result['restored'])} row(s) put back.")
    return HttpResponseRedirect(change_url)


def rollback_page(model_admin, request, object_id):
    call = McpCallLog.objects.filter(pk=object_id).first()
    if call is None:
        raise Http404("No such MCP call.")
    change_url = reverse("admin:mcp_server_mcpcalllog_change", args=[call.pk])
    if request.method == "POST":
        return _perform(request, call, change_url)
    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET", "HEAD", "POST"])
    plan, conflicts, error = _preview(call)
    context = {
        **model_admin.admin_site.each_context(request),
        "title": "Roll back MCP call",
        "call": call,
        "plan": plan,
        "conflicts": conflicts,
        "error": error,
        "change_url": change_url,
    }
    return TemplateResponse(request, TEMPLATE, context)
