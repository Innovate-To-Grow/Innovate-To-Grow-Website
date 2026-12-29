"""Resolve admin selections through the same action, queryset and object gates at review and execution."""

from ...core import PermissionDeniedError, ToolError
from ...core.admin_request import collected_messages, require_permission

MAX_PKS = 100


def selected_rows(ma, request, values, *, permission="change", limit=MAX_PKS):
    if not values or (limit is not None and len(values) > limit) or not all(type(v) in (str, int) for v in values):
        count = f"1 to {limit}" if limit is not None else "one or more"
        raise ToolError(f"'pks' must list {count} record pks.")
    model = ma.model
    pks = list(dict.fromkeys(str(model._meta.pk.to_python(value)) for value in values))
    list(model._base_manager.select_for_update().filter(pk__in=pks).order_by("pk").values_list("pk", flat=True))
    queryset = ma.get_queryset(request).filter(pk__in=pks)
    found = {str(obj.pk) for obj in queryset}
    missing = [pk for pk in pks if pk not in found]
    if missing:
        raise ToolError(f"No {model._meta.verbose_name} with pk {', '.join(missing)} (or you cannot see it).")
    for obj in queryset:
        require_permission(ma, request, "view", obj)
        if permission in {"change", "delete"}:
            require_permission(ma, request, permission, obj)
    return pks, queryset


def deletion(ma, request, selected):
    from ....audit.snapshots import SnapshotTooLargeError, rows_for_delete

    _, counts, missing, protected = ma.get_deleted_objects(selected, request)
    if missing or protected:
        raise PermissionDeniedError("I2G Admin blocks this deletion due to protected rows or missing permissions.")
    try:
        rows = rows_for_delete(selected)
    except SnapshotTooLargeError as exc:
        raise ToolError("This selection is too large to review safely. Use smaller batches in I2G Admin.") from exc
    return rows, {str(label): count for label, count in counts.items()}


def action_messages(request, action):
    """Some Admin actions explicitly process each row even when another row fails."""
    notes = collected_messages(request)
    errors = [note["message"] for note in notes if note["level"] == "error"]
    if not errors:
        return {"messages": notes}
    if action in {"activate_redirects", "duplicate_pages", "resend_invitations"} and any(
        note["level"] == "success" for note in notes
    ):
        return {"messages": notes, "partial_success": True}
    raise ToolError(" ".join(errors))
