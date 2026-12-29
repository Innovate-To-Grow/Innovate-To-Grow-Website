"""Only a server-registered, prepared closure can reach the commit step."""

from django.db import transaction
from django.http import Http404

from ...tools.admin.bridge.guard import dict_arg, guarded, text_arg
from ...tools.core import FULL, ToolError
from ...tools.core.admin_request import collected_messages
from ...tools.core.approvals import for_client
from .registry import OPERATIONS
from .replay import REPLAYABLE_MEMBER_WRITES, REPLAYABLE_SHEET_WRITES


def prepare(ctx, arguments, *, write):
    name = text_arg(arguments, "operation")
    operation = OPERATIONS.get(name)
    if operation is None:
        raise ToolError("Unknown operation. Use list_admin_capabilities for registered names.")
    if (write or ctx.call.tool == "execute_admin_operation") and operation.access != FULL:
        raise ToolError("This is a read. Use preview_admin_operation.")
    try:
        plan = operation.plan(ctx, dict_arg(arguments, "parameters"))
    except Http404 as exc:
        raise ToolError("Record not found or unavailable.") from exc
    return operation, plan


@guarded
def preview(ctx, arguments):
    # No persistence, audit markers from Admin views, or on_commit jobs from a preflight.
    with transaction.atomic():
        operation, plan = prepare(ctx, arguments, write=False)
        # Confirmation phrases and acknowledgements depend on this identifier. Service output may
        # include a nested workflow's own operation name, but it cannot select the review policy.
        result = {**plan.preview, "operation": operation.name, "description": operation.title}
        if operation.finish_in_admin or plan.finish_in_admin:
            result["finish_in_admin"] = True
        elif operation.access == FULL:
            result.pop("finish_in_admin", None)
        transaction.set_rollback(True)
    return result if ctx.call.tool == "execute_admin_operation" else for_client(result)


@guarded
def execute(ctx, arguments):
    operation, plan = prepare(ctx, arguments, write=True)
    browser = operation.finish_in_admin or plan.finish_in_admin or ctx.approved_preview.get("finish_in_admin") is True
    if browser:
        from .browser import require_submission

        require_submission(ctx)
    ctx.verify_review()
    if not ctx.approved:
        raise ToolError("An approval in I2G Admin is required.")
    ctx.note_side_effect(f"{operation.title} This workflow cannot be rolled back from MCP.")
    data = {**plan.commit(), "operation": operation.name}
    if not browser and operation.name in REPLAYABLE_MEMBER_WRITES | REPLAYABLE_SHEET_WRITES:
        from .browser import record_replay_receipt

        record_replay_receipt(ctx, data)
    return data


def messages(request):
    notes = collected_messages(request)
    errors = [x["message"] for x in notes if x["level"] == "error"]
    if errors:
        raise ToolError(" ".join(errors))
    return {"messages": notes}
