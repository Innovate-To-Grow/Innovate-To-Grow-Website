"""The "Approve or deny" page of one MCP approval request: the link an AI client hands its user.

GET shows what the client asks to do (the tool, why it needs an approval, the preview and the arguments) and who asks
(the connection, its owner and client), plus any note the preview keeps for the approving Admin alone (such as that a
member the call deactivates is an Admin, which the AI client is never told). Only the POST (CSRF-checked) decides.
Approving asks the Admin to type "approve" (in any letter case) whenever I2G Admin asks for typed confirmations
(``ADMIN_REQUIRE_CONFIRMATION``, on in production), as its own add, change and delete pages do, so this path is never
weaker than the admin's. Each decision is written to the admin history.
"""

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseNotAllowed, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse

from apps.core.utils.access import user_is_admin
from apps.mcp_server.models import McpApproval
from apps.mcp_server.services.tools.core import approvals

from .display import pretty_json_html

TEMPLATE = "admin/mcp_server/approval.html"
CONFIRMATION_WORD = "approve"
# The check ignores letter case and surrounding spaces, so the message does not say "exactly".
TYPE_TO_APPROVE = f'To approve, type "{CONFIRMATION_WORD}" in the box (any letter case).'
TOO_LATE = "Not recorded: this request was already decided, has lapsed, or its connection has ended."


def typing_required() -> bool:
    return getattr(settings, "ADMIN_REQUIRE_CONFIRMATION", True)


def decision_page(model_admin, request, object_id):
    if not user_is_admin(request.user):
        raise PermissionDenied
    approval = McpApproval.objects.select_related("connection__owner").filter(pk=object_id).first()
    if approval is None:
        raise Http404("No such approval request.")
    change_url = reverse("admin:mcp_server_mcpapproval_change", args=[approval.pk])
    if request.method == "POST":
        return _decide(model_admin, request, approval, change_url)
    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET", "HEAD", "POST"])
    context = {
        **model_admin.admin_site.each_context(request),
        "title": "Approve or deny an MCP call",
        "approval": approval,
        "connection": approval.connection,
        "preview_html": pretty_json_html(approvals.for_client(approval.preview)),
        "approver_note": approvals.approver_note(approval.preview),
        "arguments_html": pretty_json_html(approval.arguments),
        "typing_required": typing_required(),
        "confirmation_word": CONFIRMATION_WORD,
        "change_url": change_url,
    }
    return TemplateResponse(request, TEMPLATE, context)


def _decide(model_admin, request, approval, change_url):
    decision = request.POST.get("decision")
    if decision not in ("approve", "deny"):
        messages.error(request, "Choose Approve or Deny.")
        return HttpResponseRedirect(request.path)
    approve = decision == "approve"
    typed = request.POST.get("confirmation_word", "").strip().lower()
    if approve and typing_required() and typed != CONFIRMATION_WORD:
        messages.error(request, TYPE_TO_APPROVE)
        return HttpResponseRedirect(request.path)
    if not approvals.decide(approval, by=request.user, approve=approve):
        messages.error(request, TOO_LATE)
        return HttpResponseRedirect(change_url)
    verb = "Approved" if approve else "Denied"
    model_admin.log_change(request, approval, f"{verb} the MCP call {approval.tool}.")
    if approve:
        messages.success(
            request,
            f"Approved. The AI client may now run {approval.tool} once, with exactly these arguments, within ten "
            "minutes.",
        )
    else:
        messages.success(request, f"Denied. The AI client is refused {approval.tool} with these arguments.")
    return HttpResponseRedirect(change_url)
