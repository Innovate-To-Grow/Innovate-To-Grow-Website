"""Owner-only final submissions and scoped receipts for reviewed member and contact writes."""

from django.db import transaction
from django.utils import timezone

from apps.mcp_server.models import McpApproval

from ...tools.core import PermissionDeniedError, ToolError, approvals
from ...tools.core.runner import run_tool
from .registry import OPERATIONS, PK, Plan, register_operation
from .replay import (
    REPLAYABLE_MEMBER_WRITES,
    REPLAYABLE_SHEET_WRITES,
    SEND_VERIFICATION_WRITES,
    TICKET_REPLAY_OPERATIONS,
)

EXECUTE = "execute_admin_operation"
REPLAYABLE_OWNER_WRITES = REPLAYABLE_MEMBER_WRITES | REPLAYABLE_SHEET_WRITES | TICKET_REPLAY_OPERATIONS
LEGACY_BROWSER_WRITES = REPLAYABLE_OWNER_WRITES | SEND_VERIFICATION_WRITES | {"mail.SmsConfig.change"}


def expire_proposal(approval):
    McpApproval.objects.filter(pk=approval.pk, status=McpApproval.Status.PENDING).update(expires_at=timezone.now())


def browser_step(approval):
    if approval.tool != EXECUTE:
        return False
    op = OPERATIONS.get(approval.arguments.get("operation"))
    return bool(
        op and (op.finish_in_admin or op.name in LEGACY_BROWSER_WRITES) and approval.preview.get("finish_in_admin")
    )


def replay_requires_typing(approval):
    if approval.tool != EXECUTE:
        return False
    operation = approval.preview.get("operation")
    return operation in REPLAYABLE_OWNER_WRITES | SEND_VERIFICATION_WRITES | {
        "forms.delete_responses",
        "monitor.address_action",
        "rollback.selected",
        "connection.revoke",
        "connection.revoke_selected",
        "jobs.retry",
    } or (operation == "mail.SmsConfig.change" and "personal_links_to_revoke" in approval.preview)


def require_submission(ctx):
    # Only submit() attaches a real approval instance to a CSRF-checked Admin request.
    decision = getattr(ctx.request, "_i2g_admin_submission", None)
    if not (
        isinstance(decision, McpApproval)
        and ctx.request.method == "POST"
        and decision.pk == ctx.approval_id
        and ctx.user.pk == ctx.request.user.pk == decision.connection.owner_id
    ):
        raise PermissionDeniedError("Only the signed-in owner can apply this change in I2G Admin.")


@transaction.atomic
def submit(approval, request):
    """Decide and use one pending proposal inside the same transaction, with no transferable approved state."""
    if (
        not browser_step(approval)
        or request.method != "POST"
        or approval.connection.owner_id != request.user.pk
        or approvals.arguments_hash(approval.arguments) != approval.arguments_hash
        or not approvals.decide(approval, by=request.user, approve=True)
    ):
        raise ToolError("This proposal cannot be applied. Review the current values in I2G Admin.")
    request._i2g_admin_submission = approval
    try:
        result = run_tool(
            name=EXECUTE,
            arguments=approval.arguments,
            user=request.user,
            connection=approval.connection,
            request=request,
            client_name="I2G Admin (owner submission)",
            client_ip=request.META.get("REMOTE_ADDR"),
        )
    finally:
        del request._i2g_admin_submission
    if result.get("isError"):
        raise ToolError(result["content"][0]["text"])
    data = result.get("structuredContent", {})
    approval.refresh_from_db()
    if approval.status != McpApproval.Status.USED or data.get("operation") != approval.arguments["operation"]:
        raise ToolError("The proposal could not be applied. Check its status in I2G Admin.")
    approval.preview = {**approval.preview, "receipt": _receipt(data)}
    approval.save(update_fields=["preview", "updated_at"])


def record_replay_receipt(ctx, data):
    if receipt := _receipt(data):
        McpApproval.objects.filter(pk=ctx.approval_id, execution_call=ctx.call).update(
            preview={**ctx.approved_preview, "receipt": receipt},
            updated_at=timezone.now(),
        )


def _receipt(data):
    # Only operation-specific, reviewed fields enter the receipt.
    receipt = {
        key: data[key]
        for key in (
            "pk",
            "selected",
            "changed",
            "enabled",
            "interval",
            "normalized",
            "duplicates_deleted",
            "registrations",
            "scheduled_after_commit",
        )
        if key in data
    }
    if data["operation"] == "member.access":
        receipt["admin_role"] = data["admin_role"]
    if data["operation"] == "members.apply":
        receipt.update(status=data["status"], outcomes=data["outcomes"])
    return receipt


@register_operation(
    "approval.status",
    "Check a decision and its execution on this connection. Only the owner can finish a browser submission.",
    "mcp_server.McpApproval",
    permission="view",
    fields={"approval_id": PK},
    read=True,
)
def status(inv):
    from ...tools.admin.bridge.lookup import load_object

    row = load_object(inv.ma, inv.request, inv.params["approval_id"])
    if row.connection_id != inv.ctx.connection.pk or row.connection.owner_id != inv.ctx.user.pk:
        raise PermissionDeniedError("This decision belongs to a different connection.")
    inv.ctx.count_rows(1)
    browser = browser_step(row)
    member_write = (
        row.tool == EXECUTE and row.arguments.get("operation") in REPLAYABLE_MEMBER_WRITES | REPLAYABLE_SHEET_WRITES
    )
    return Plan(
        {
            "status": "expired" if row.is_lapsed else row.status,
            "execution": row.execution_call.status if row.execution_call_id else None,
            "finish_in_admin": browser,
            "receipt": row.preview.get("receipt", {}) if browser or member_write else {},
        }
    )
