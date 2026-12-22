"""D-1: the ``inlines`` argument of ``create_record`` / ``update_record``, turned into what the change page posts.

``inlines`` names inlines of the parent's change page by their model label (describe_model lists them) and lists row
operations for each: ``{"values": {...}}`` adds a row, ``{"pk": ..., "values": {...}}`` changes one, ``{"pk": ...,
"delete": true}`` deletes one. Each named inline is submitted as the page submits it: its management form and every
row the page shows, the rows the call does not name with the values the page shows (so they stay as they are), the
named ones with the call's values over them, and each new row on top of what an empty row shows. The admin's own
formset then validates and saves them (``formsets``), so the inline's form, its formset's ``clean`` (one spelling per
sponsor, the agenda's ordering) and its permissions decide, as for a person. Inlines the call does not name are not
submitted and stay untouched.

Per-child write rules stay: rows are written only for a child model the generic tools could write if it had an admin
of its own (``is_writable_target``: sign-in contacts, credentials, logs and settings stay refused), and only through
fields a form may set over MCP (hidden, read-only and refused form-only fields are refused, as on the parent).
Deleting a row, or a change a gate lists, waits for an Admin's approval with the parent's (``writes.save``).
"""

from django.core.exceptions import ValidationError
from django.forms.formsets import DELETION_FIELD_NAME

from ...core import PermissionDeniedError, ToolError
from ...core.admin_request import build_admin_request
from ..bridge.exposure import is_writable_target
from .formsets import InlinePlan, InlineWrite
from .rows import admin_formsets, checked_values, operation, row_data

SHAPE = (
    "'inlines' must be an object: an inline's model label (describe_model lists them) → a list of row operations, "
    'e.g. {"event.Ticket": [{"values": {"name": "General"}}]}.'
)


def plan_inlines(ctx, model_admin, obj, argument) -> InlinePlan:
    """The POST data and the per-inline plan for ``argument`` on ``obj`` (``None`` when the parent is new);
    ToolError (nothing saved yet) for anything the page would not let the owner do."""
    if not isinstance(argument, dict) or not argument:
        raise ToolError(SHAPE)
    request = build_admin_request(ctx, method="GET")
    tables = {}
    for formset_class, inline, prefix in admin_formsets(model_admin, request, obj):
        tables.setdefault(inline.model._meta.label_lower, []).append((formset_class, inline, prefix))
    plan = InlinePlan()
    for label, items in argument.items():
        found = tables.get(str(label).strip().lower())
        if not found:
            names = ", ".join(sorted(table[0][1].model._meta.label for table in tables.values())) or "none"
            raise ToolError(f"{model_admin.model._meta.label} has no inline '{label}' for you. Its inlines: {names}.")
        if len(found) > 1:
            raise ToolError(f"{label} rows are in more than one table of this page; edit them in I2G Admin.")
        write = _plan_inline(request, obj, *found[0], items, plan.data)
        plan.writes.append(write)
    return plan


def _plan_inline(request, obj, formset_class, inline, prefix, items, data) -> InlineWrite:
    child = inline.model
    label, plural = child._meta.label, child._meta.verbose_name_plural
    if not is_writable_target(child):
        raise ToolError(f"{label} rows are read-only over MCP; change them in I2G Admin.")
    if not isinstance(items, list) or not items:
        raise ToolError(f"'inlines' → {label} must be a non-empty list of row operations. {SHAPE}")
    unbound = formset_class(instance=obj, prefix=prefix, queryset=inline.get_queryset(request))
    forms = {str(form.instance.pk): form for form in unbound.initial_forms}
    write = InlineWrite(inline, prefix, shown={pk: form.instance for pk, form in forms.items()})
    write.before = {pk: _stored(row) for pk, row in write.shown.items()}
    managed = {child._meta.pk.name, unbound.fk.name}
    readonly = {name for name in inline.get_readonly_fields(request, obj) if isinstance(name, str)}
    named, adds = {}, []
    for index, item in enumerate(items):
        where = f"inlines → {label} [{index}]"
        pk, values, delete = operation(item, where)
        form = unbound.empty_form if pk is None else forms.get(_pk_text(child, pk))
        if form is None:
            raise ToolError(f"{where}: no {child._meta.verbose_name} with pk {pk} here (get_record lists the rows).")
        values = checked_values(child, form, values, readonly, managed, where)
        if pk is None:
            adds.append(values)
            continue
        pk = str(form.instance.pk)
        if pk in named:
            raise ToolError(f"{where}: the row with pk {pk} is named twice; give one operation per row.")
        named[pk] = None if delete else values
    write.deletes = [pk for pk, values in named.items() if values is None]
    write.changes = [pk for pk, values in named.items() if values is not None]
    write.adds = len(adds)
    _check_permissions(request, obj, inline, unbound, write, plural)
    data.update(_management(prefix, len(forms) + len(adds), len(forms), unbound))
    skip = managed | {DELETION_FIELD_NAME}
    for index, (pk, form) in enumerate(forms.items()):
        row_prefix = f"{prefix}-{index}"
        data.update(_rows(form, row_prefix, named.get(pk) or {}, skip, f"inlines → {label} pk {pk}"))
        data[f"{row_prefix}-{child._meta.pk.name}"] = pk
        if pk in write.deletes:
            data[f"{row_prefix}-{DELETION_FIELD_NAME}"] = "on"
    for offset, values in enumerate(adds):
        row_prefix = f"{prefix}-{len(forms) + offset}"
        data.update(_rows(unbound.empty_form, row_prefix, values, skip, f"inlines → {label} new row {offset + 1}"))
    return write


def _check_permissions(request, obj, inline, unbound, write, plural) -> None:
    """Refuse what the page would not let the owner do (it would silently drop it instead)."""
    if write.adds and not inline.has_add_permission(request, obj):
        raise PermissionDeniedError(f"I2G Admin does not allow you to add {plural} here.")
    if write.changes and not inline.has_change_permission(request, obj):
        raise PermissionDeniedError(f"I2G Admin does not allow you to change {plural} here.")
    if write.deletes and not (unbound.can_delete and inline.has_delete_permission(request, obj)):
        raise PermissionDeniedError(f"I2G Admin does not allow you to delete {plural} here.")
    rows = len(write.shown) - len(write.deletes) + write.adds
    if write.adds and rows > unbound.max_num:
        raise ToolError(f"This page holds at most {unbound.max_num} {plural}; the call would leave {rows}.")


def _management(prefix: str, total: int, initial: int, unbound) -> dict:
    return {
        f"{prefix}-TOTAL_FORMS": total,
        f"{prefix}-INITIAL_FORMS": initial,
        f"{prefix}-MIN_NUM_FORMS": unbound.min_num,
        f"{prefix}-MAX_NUM_FORMS": unbound.max_num,
    }


def _rows(form, row_prefix: str, values: dict, skip, where: str) -> dict:
    try:
        return row_data(form, row_prefix, values, skip)
    except ToolError as exc:
        raise ToolError(f"{where}: {exc}") from exc


def _pk_text(child, pk) -> str | None:
    """``pk`` as the page writes it (``str(row.pk)``), or None when it cannot be one of the model's pks."""
    try:
        return str(child._meta.pk.to_python(pk))
    except ValidationError:
        return None


def _stored(row) -> dict:
    """The row's stored values by field name (foreign keys as pks), as ``gates.before_values`` keeps them."""
    return {field.name: getattr(row, field.attname) for field in row._meta.concrete_fields}
