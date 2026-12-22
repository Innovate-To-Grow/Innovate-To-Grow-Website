"""What describe_model says about an inline: whether its rows can be written with the parent (D-1), and how."""

from ..bridge.exposure import is_writable_target
from .rows import settable_fields

READ_ONLY = "Inline rows are read-only over MCP; edit them in I2G Admin."
OPERATIONS = (
    'a list of row operations: {"values": {...}} adds a row, {"pk": ..., "values": {...}} changes one, '
    '{"pk": ..., "delete": true} deletes one'
)


def allowed_operations(inline, request, obj=None) -> list[str]:
    """``add`` / ``change`` / ``delete``: what the owner may do to this inline's rows over MCP, as on the page."""
    child = inline.model
    if not is_writable_target(child):
        return []
    formset_class = inline.get_formset(request, obj)
    managed = {child._meta.pk.name}
    settable = bool(settable_fields(child, formset_class.form.base_fields, managed))
    allowed = []
    if settable and formset_class.max_num > 0 and inline.has_add_permission(request, obj):
        allowed.append("add")
    if settable and inline.has_change_permission(request, obj):
        allowed.append("change")
    if formset_class.can_delete and inline.has_delete_permission(request, obj):
        allowed.append("delete")
    return allowed


def inline_note(inline, request, obj=None) -> str:
    """The describe_model note of one inline."""
    allowed = allowed_operations(inline, request, obj)
    if not allowed:
        return READ_ONLY
    label = inline.model._meta.label
    note = (
        f"Write these rows with the parent's create_record or update_record, in 'inlines' under \"{label}\": "
        f"{OPERATIONS}. You may {', '.join(allowed)} rows here."
    )
    if "delete" in allowed:
        note += " Deleting a row needs full access and an Admin's approval."
    return note
