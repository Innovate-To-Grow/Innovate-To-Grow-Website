"""``delete_record``: the admin's delete page in two steps — a preview of everything that goes, then, once an Admin
approved exactly this call in I2G Admin (``core.approvals``), the delete.

The preview is the admin's own ``get_deleted_objects`` (the list a person sees on the "Are you sure?" page,
cascades included), and a delete the admin would block (protected rows, missing permissions) is refused in both
steps. Every removed row is snapshotted for rollback first; a delete too large to snapshot is refused rather than
made unrecoverable.
"""

import json

from django.db import IntegrityError
from django.utils.html import strip_tags

from apps.core.services.db_tools.safe_orm import record_repr

from ....audit.snapshots import SnapshotTooLargeError, rows_for_delete
from ...core import APPROVAL_NOTE, FULL, Tool, ToolError, register
from ...core.admin_request import collected_messages, require_permission
from ...members import admin_accounts
from ...sheets import write_syncs
from ..bridge.guard import guarded
from ..bridge.lookup import MODEL_PARAM, PK_PARAM, load_object, open_admin, pk_arg

MAX_LISTED = 100


def _prepare(ctx, arguments: dict):
    model, model_admin, request = open_admin(ctx, arguments, write=True)
    require_permission(model_admin, request, "delete")
    obj = load_object(model_admin, request, pk_arg(arguments), permission="delete")
    removal = admin_accounts.check_removal(model, request, [obj], action=admin_accounts.DELETE)
    deleted, model_count, perms_needed, protected = model_admin.get_deleted_objects([obj], request)
    if perms_needed or protected:
        blocked = {
            "permissions_needed": sorted(str(name) for name in perms_needed),
            "protected": [strip_tags(str(item)) for item in protected][:MAX_LISTED],
        }
        raise ToolError(f"I2G Admin will not delete {record_repr(obj)}: " + json.dumps(blocked, ensure_ascii=False))
    counts = {str(name): count for name, count in model_count.items()}
    try:
        rows = rows_for_delete([obj])
    except SnapshotTooLargeError as exc:
        raise ToolError(f"{exc} Delete it in I2G Admin instead, where the full list is shown.") from exc
    labels = _flatten(deleted)
    ctx.bind_rows(rows, deleted=labels)
    return model, model_admin, request, obj, labels, counts, rows, removal


def _flatten(nested) -> list[str]:
    flat = []
    for item in nested:
        if isinstance(item, list | tuple):
            flat.extend(_flatten(item))
        else:
            flat.append(strip_tags(str(item)))
    return flat


@guarded
def preview_delete(ctx, arguments: dict) -> dict:
    model, _admin, _request, obj, deleted, counts, _rows, removal = _prepare(ctx, arguments)
    return {
        "action": f"Delete {model._meta.verbose_name} {record_repr(obj)}",
        "model": model._meta.label,
        "pk": str(obj.pk),
        "would_delete": deleted[:MAX_LISTED],
        "would_delete_total": len(deleted),
        "model_count": counts,
        **(admin_accounts.deletion_review() if removal else {}),
    }


@guarded
def delete_record(ctx, arguments: dict) -> dict:
    model, model_admin, request, obj, _deleted, counts, rows, removal = _prepare(ctx, arguments)
    pk, text = str(obj.pk), record_repr(obj)
    pending = ctx.begin_change("delete", model._meta.label, rows, object_pk=pk, object_repr=text)
    model_admin.log_deletions(request, [obj])
    try:
        model_admin.delete_model(request, obj)
    except IntegrityError as exc:
        raise ToolError("The database refused the delete. Check for protected related records.") from exc
    ctx.finish_change(pending, [])
    if removal:
        ctx.mark_partial()
        ctx.note_side_effect(admin_accounts.REMOVAL_EFFECT)
    write_syncs.note_write_syncs(ctx, request, rows, deleted=True)
    return {"deleted": text, "pk": pk, "model_count": counts, "messages": collected_messages(request)}


DELETE_RECORD = Tool(
    name="delete_record",
    title="Delete an admin record",
    description=(
        "Delete one I2G Admin record and everything the admin deletes with it. The preview lists every row that "
        "would go." + APPROVAL_NOTE
    ),
    handler=delete_record,
    preview=preview_delete,
    input_schema={"properties": {"model": MODEL_PARAM, "pk": PK_PARAM}, "required": ["model", "pk"]},
    access=FULL,
    approval_reason="Deletes a record and everything I2G Admin deletes with it.",
)

register(DELETE_RECORD)
