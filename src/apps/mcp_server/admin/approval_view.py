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
from apps.mail.admin.campaign.views.lookup import confirmation_matches
from apps.mcp_server.services.operations.framework.browser import browser_step, expire_proposal, submit
from apps.mcp_server.services.tools.core import ToolError, approvals

from .display import pretty_json_html

TEMPLATE = "admin/mcp_server/approval.html"
CONFIRMATION_WORD = "approve"
CAMPAIGN_SENDS = {"send_email_campaign", "send_sms_campaign"}
WORKFLOW_WORDS = {
    "forms.delete_responses": "DELETE",
    "helpdesk.Ticket.merge_tickets": "MERGE",
    "helpdesk.Ticket.mark_spam": "SPAM",
    "projects.publish_all": "publish all",
    "projects.import": "import",
    "members.apply": "import",
    "member.switch_primary": "switch",
}
# Ordinary approvals ignore letter case and surrounding spaces.
TYPE_TO_APPROVE = f'To approve, type "{CONFIRMATION_WORD}" in the box (any letter case).'
TOO_LATE = "Not recorded: this request was already decided, has lapsed, or its connection has ended."


def confirmation_word(approval):
    if approval.tool == "update_winners_display":
        return approval.preview.get("confirmation_phrase", CONFIRMATION_WORD)
    if approval.tool in CAMPAIGN_SENDS:
        return approval.preview.get("name") or CONFIRMATION_WORD
    if approval.tool == "execute_admin_operation":
        preview = approval.preview
        operation = preview.get("operation")
        if operation == "monitor.address_action":
            return preview.get("typed") or CONFIRMATION_WORD
        if operation == "tickets.send" and preview.get("event"):
            return preview["event"]
        if operation == "jobs.retry" and preview.get("duplicate_risk"):
            return "retry with duplicate risk"
        return WORKFLOW_WORDS.get(operation, CONFIRMATION_WORD)
    return CONFIRMATION_WORD


def needs_backup_ack(approval):
    return (
        approval.tool == "execute_admin_operation" and approval.preview.get("operation") == "registration.sheet_layout"
    )


def typing_required(approval) -> bool:
    if browser_step(approval):
        return True
    if approval.tool == "execute_admin_operation" and approval.preview.get("operation") in {
        "forms.delete_responses",
        "monitor.address_action",
        "jobs.retry",
    }:
        return True
    return getattr(settings, "ADMIN_REQUIRE_CONFIRMATION", True)


def decision_page(model_admin, request, object_id):
    if not user_is_admin(request.user):
        raise PermissionDenied
    approval = model_admin.get_queryset(request).select_related("connection__owner").filter(pk=object_id).first()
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
        "typing_required": typing_required(approval),
        "backup_ack": needs_backup_ack(approval),
        "finish_in_admin": browser_step(approval),
        "confirmation_word": confirmation_word(approval),
        "change_url": change_url,
    }
    return TemplateResponse(request, TEMPLATE, context)


def _confirmation_error(approval, post):
    """The signed-in reviewer must acknowledge the specific effects before any grant or submission."""
    if approval.preview.get("attest_address") and post.get("address_acknowledged") != "on":
        return "Confirm that the member verified this replacement address."
    if approval.preview.get("includes_original") and post.get("quote_acknowledged") != "on":
        return "Check that every To and Cc recipient may receive the original message."
    if needs_backup_ack(approval) and (
        post.get("backup_acknowledged") != "on"
        or (approval.preview.get("warnings") and post.get("warnings_acknowledged") != "on")
    ):
        return "Acknowledge the sheet backup and any warnings before approving."
    typed = post.get("confirmation_word", "").strip()
    word = confirmation_word(approval)
    exact = approval.tool == "execute_admin_operation" and (
        approval.preview.get("operation") == "forms.delete_responses"
        or (approval.preview.get("operation") == "tickets.send" and approval.preview.get("event"))
    )
    if approval.tool in CAMPAIGN_SENDS:
        exact = True
        matches = confirmation_matches(typed, word)
    else:
        matches = typed == word if exact else typed.lower() == word.strip().lower()
    if typing_required(approval) and not matches:
        return f'Type "{word}" exactly.' if exact else TYPE_TO_APPROVE.replace(f'"{CONFIRMATION_WORD}"', f'"{word}"')
    return ""


def _decide(model_admin, request, approval, change_url):
    decision = request.POST.get("decision")
    apply_now = browser_step(approval)
    if decision not in ("apply" if apply_now else "approve", "deny"):
        messages.error(request, "Choose Approve or Deny.")
        return HttpResponseRedirect(request.path)
    approve = decision != "deny"
    if approve and (error := _confirmation_error(approval, request.POST)):
        messages.error(request, error)
        return HttpResponseRedirect(request.path)
    if approve and apply_now:
        try:
            submit(approval, request)
        except ToolError as exc:
            expire_proposal(approval)
            model_admin.log_change(request, approval, "The owner submission failed. No approval was issued.")
            messages.error(request, str(exc))
            return HttpResponseRedirect(request.path)
        outcome = approval.preview["receipt"].get("status")
        if outcome and outcome != "applied":
            model_admin.log_change(request, approval, f"Member import returned {outcome}.")
            messages.warning(request, f"Member import returned {outcome}. Review the batch before continuing.")
            return HttpResponseRedirect(change_url)
        model_admin.log_change(request, approval, "Applied the reviewed changes in I2G Admin.")
        messages.success(request, "Applied in I2G Admin. No further action is needed in the AI client.")
        return HttpResponseRedirect(change_url)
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
