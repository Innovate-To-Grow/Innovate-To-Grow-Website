"""Human-readable decisions from the stored request, shared by the inbox, decision and history pages."""

from apps.mcp_server.models import McpApproval, McpCallLog
from apps.mcp_server.services.audit.display import pretty_json
from apps.mcp_server.services.tools.core import approvals, get_tool

from .approval_changes import CAMPAIGNS, RECORDS, organize
from .approval_fields import clean, label, record_target, review_preview

Status = McpApproval.Status
ORDINARY_FORMS = {"cms_create_page", "cms_update_page", "create_record", "update_record"}
DELETE = {"cms_delete_page", "cms_delete_block", "delete_record"}
TITLES = {
    "cms_delete_page": "Delete page",
    "cms_delete_block": "Delete page block",
    "cms_update_block": "Edit a live page block",
    "cms_insert_block": "Add a live page block",
    "cms_move_blocks": "Reorder live page blocks",
    "cms_replace_blocks": "Replace page blocks",
    "send_email_campaign": "Send email campaign",
    "send_sms_campaign": "Send SMS campaign",
    "send_test_email": "Send a test email",
    "delivery.test_email": "Send a test email",
    "cms.preview": "Create a temporary page preview",
    "campaign.duplicate": "Copy a campaign",
    "authn.AdminInvitation.add": "Send an Admin invitation",
    "authn.AdminInvitation.resend_invitations": "Resend Admin invitations",
    "authn.AdminInvitation.cancel_invitations": "Cancel Admin invitations",
    "member.access": "Change member access",
    "sponsor.merge": "Merge sponsors",
    "tickets.send": "Send ticket emails",
    "forms.delete_responses": "Delete form responses",
    "registration.sheet_layout": "Change the registration sheet",
}


def ordinary_save(approval):
    # Only the validated write gate marks a form as ordinary. Neither the POST nor the grant selects this.
    return approval.tool in ORDINARY_FORMS and approval.preview.get("ordinary_save") is True


def can_decide(approval):
    return approval.is_open and bool(approval.connection_id) and approval.connection.is_active


def state_label(approval):
    if approval.status == Status.USED and approval.execution_call_id:
        if approval.execution_call.status != McpCallLog.Status.SUCCESS:
            return "Execution failed"
    if approval.status in {Status.APPROVED, Status.PENDING} and not approval.is_lapsed:
        if not approval.connection_id or not approval.connection.is_active:
            return "Connection ended"
        if approval.status == Status.APPROVED:
            return "Approved, waiting for client"
    return approval.state_label()


def requested_by(connection):
    if not connection:
        return ""
    owner = connection.owner
    return owner.get_full_name() or owner.get_primary_email() or owner.email or str(owner.pk)


def _page_title(approval):
    if approval.tool == "cms_create_page":
        return {
            "published": "Create and publish a page",
            "draft": "Create a draft page",
        }.get(approval.arguments.get("status", "draft"), "Create a page")
    status = approval.arguments.get("fields", {}).get("status")
    previous = approval.preview.get(approvals.ADMIN_REVIEW, {}).get("page") or approval.preview.get("page", {})
    if status == "published" and previous.get("status") != "published":
        return "Publish page"
    if status in {"draft", "archived"} and previous.get("status") == "published":
        return "Unpublish page"
    return (
        "Edit a draft page" if previous.get("status") == "draft" and ordinary_save(approval) else "Edit page settings"
    )


def action_title(approval):
    name, preview = approval.tool, approval.preview
    if name in {"cms_create_page", "cms_update_page"}:
        return _page_title(approval)
    if name == "execute_admin_operation":
        operation = preview.get("operation", "")
        parts = operation.split(".")
        if len(parts) == 3 and operation not in TITLES and parts[-1] in {"add", "change", "export"}:
            verb = {"add": "Create", "change": "Edit", "export": "Export"}[parts[-1]]
            return f"{verb} {label(parts[1]).lower()}"
        return TITLES.get(operation) or preview.get("description") or "Run an Admin operation"
    if name == "run_admin_action" and preview.get("description"):
        return preview["description"]
    if name in RECORDS and (model := preview.get("model") or approval.arguments.get("model")):
        verb = {"create_record": "Create", "update_record": "Edit", "delete_record": "Delete"}[name]
        return f"{verb} {label(model.split('.')[-1]).lower()}"
    tool = get_tool(name)
    return TITLES.get(name) or (tool.title if tool else label(name))


def target_label(approval):
    preview, args = approval.preview, approval.arguments
    if member := preview.get("member"):
        if isinstance(member, dict) and member.get("email"):
            return member["email"]
    if approval.tool in RECORDS:
        return record_target(preview)
    if approval.tool.startswith("cms_"):
        page = preview.get("page") or preview.get(approvals.ADMIN_REVIEW, {}).get("page", {})
        return page.get("title") or preview.get("title") or args.get("title") or preview.get("route")
    return preview.get("name") or preview.get("recipient") or preview.get("to") or preview.get("keep")


def impact(approval):
    preview = approval.preview
    if approval.tool == "cms_create_page" and approval.arguments.get("status", "draft") == "draft":
        return "The new page will stay in draft. It won’t appear on the public site."
    if approval.tool == "cms_update_page" and ordinary_save(approval):
        return "These changes won’t publish the page."
    if approval.tool == "cms_delete_page" and "blocks" in preview:
        count = preview["blocks"]
        return f"This deletes the page and {count} content block{'s' if count != 1 else ''}."
    if approval.tool in CAMPAIGNS and "recipient_count" in preview:
        count = preview["recipient_count"]
        return f"This queues delivery to {count} recipient{'s' if count != 1 else ''}. Delivery cannot be undone."
    if approval.tool == "execute_admin_operation":
        if preview.get("operation") == "member.access" and preview.get("request"):
            return preview["request"]
        if preview.get("operation") == "authn.AdminInvitation.add":
            return "Sends an invitation email and cancels any pending invitations for the same address."
        if preview.get("operation") in TITLES:
            return preview.get("description") or approval.reason
    return approval.reason


def _button(approval):
    if approval.tool in DELETE:
        return "Approve deletion"
    if approval.tool.startswith("send_") or approval.preview.get("operation") in {
        "delivery.test_email",
        "tickets.send",
    }:
        return "Approve sending"
    if ordinary_save(approval):
        return (
            "Approve draft"
            if approval.tool == "cms_create_page" and approval.arguments.get("status", "draft") == "draft"
            else "Approve save"
        )
    if approval.tool == "cms_update_page":
        return {"Publish page": "Approve publication", "Unpublish page": "Approve removal from site"}.get(
            action_title(approval), "Approve page edit"
        )
    return "Approve request"


def _outcome(approval):
    if approval.status == Status.DENIED:
        return "This request was denied. The client cannot use it."
    if approval.status == Status.USED:
        if approval.execution_call_id and approval.execution_call.status != McpCallLog.Status.SUCCESS:
            return "Execution did not finish successfully. Check the call log before retrying."
        if approval.preview.get("receipt", {}).get("status") not in {None, "applied"}:
            return "Review the batch outcome before continuing."
        return "This approval has been used. See the execution record for the result."
    if approval.is_lapsed:
        # Stale data and access changes also invalidate an approval before its original deadline.
        return "This review is no longer valid. Ask the client to check the latest data and submit a new request."
    if not approval.connection_id or not approval.connection.is_active:
        return "The connection has ended. This request can no longer be used."
    if approval.status == Status.APPROVED:
        return "Waiting for the AI client. Return to the client and ask it to repeat this exact request once."
    return ""


def review_context(approval):
    snapshot = approvals.for_client(approval.preview)
    redacted = clean(snapshot)
    preview = review_preview(approval.tool, snapshot, redacted)
    arguments = clean(approval.arguments)
    private = clean(approval.preview.get(approvals.ADMIN_REVIEW, {}))
    return {
        "title": action_title(approval),
        "target": target_label(approval) if approval.tool in RECORDS else "",
        "state": state_label(approval),
        "impact": impact(approval),
        "button": _button(approval),
        "deleting": approval.tool in DELETE,
        "outcome": _outcome(approval),
        "preview_json": pretty_json(redacted),
        "arguments_json": pretty_json(arguments),
        **organize(approval.tool, preview, arguments, private),
    }
