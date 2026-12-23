"""One inline table as its change page submits it: the formsets the page builds, each row's POST data, and the
row operations of the ``inlines`` argument checked against the inline's form."""

from django import forms
from django.forms.formsets import DELETION_FIELD_NAME, ORDERING_FIELD_NAME

from ...core import ToolError
from ..bridge.form_data import field_data, form_name, shown_value
from ..bridge.form_only import is_form_only_refused, is_hidden, is_settable

OPERATION_KEYS = frozenset({"pk", "values", "delete"})
# The formset's own columns: the AI never sets them as values (``delete`` deletes a row).
FORMSET_FIELDS = frozenset({DELETION_FIELD_NAME, ORDERING_FIELD_NAME})


def admin_formsets(model_admin, request, obj):
    """``(FormSet, inline, prefix)`` for each inline of the page, prefixed as ``ModelAdmin._create_formsets`` does:
    a second table of the same rows gets ``-2``."""
    args = [request] if obj is None else [request, obj]
    seen = {}
    for formset_class, inline in model_admin.get_formsets_with_inlines(*args):
        prefix = formset_class.get_default_prefix()
        seen[prefix] = seen.get(prefix, 0) + 1
        if seen[prefix] != 1 or not prefix:
            prefix = f"{prefix}-{seen[prefix]}"
        yield formset_class, inline, prefix


def operation(item, where: str) -> tuple[object, dict, bool]:
    """``(pk or None, values, delete)`` of one row operation: ``{"values"}`` adds a row, ``{"pk", "values"}``
    changes one, ``{"pk", "delete": true}`` deletes one."""
    if not isinstance(item, dict):
        raise ToolError(
            f"{where} must be an object with 'values' (a new row), 'pk' and 'values', or 'pk' and 'delete'."
        )
    unknown = sorted(str(key) for key in item if key not in OPERATION_KEYS)
    if unknown:
        raise ToolError(f"{where} has unknown keys {', '.join(unknown)}; a row operation takes pk, values and delete.")
    pk, values, delete = item.get("pk"), item.get("values"), item.get("delete", False)
    if not isinstance(delete, bool):
        raise ToolError(f"{where}: 'delete' must be true or false.")
    if pk is not None and (isinstance(pk, bool) or not isinstance(pk, str | int) or pk == ""):
        raise ToolError(f"{where}: 'pk' must be the row's pk as get_record shows it.")
    if delete:
        if pk is None or "values" in item:
            raise ToolError(f"{where}: deleting a row takes its 'pk' and no 'values'.")
        return pk, {}, True
    if not isinstance(values, dict) or not values:
        raise ToolError(f"{where}: give 'values' (field → value) to add a row, or with its 'pk' to change it.")
    return pk, values, False


def checked_values(child, form, values: dict, readonly, managed, where: str) -> dict:
    """``values`` renamed to the inline form's field names; ToolError for a field that is hidden, read-only, one of
    the formset's own, a refused form-only field or not on the form (listing the ones the AI may set)."""
    renamed = {}
    for name, value in values.items():
        name = form_name(child, form.fields, str(name))
        if is_hidden(child, name, write=True):
            raise ToolError(f"{where}: '{name}' cannot be written over MCP.")
        if name in readonly:
            raise ToolError(f"{where}: '{name}' is read-only in I2G Admin.")
        if name in managed or name in FORMSET_FIELDS or name not in form.fields:
            allowed = settable_fields(child, form.fields, managed)
            raise ToolError(f"{where}: '{name}' is not on the inline form. Fields you can set: {', '.join(allowed)}.")
        if name in renamed or form.fields[name].disabled:
            raise ToolError(f"{where}: '{name}' is not an editable inline field or was specified twice.")
        if is_form_only_refused(child, name):
            raise ToolError(
                f"{where}: '{name}' is an option of the inline form, not a stored field, so it cannot be set over MCP."
            )
        renamed[name] = value
    return renamed


def settable_fields(child, form_fields, managed) -> list[str]:
    """The inline form's fields an AI may give a value for."""
    skip = set(managed) | FORMSET_FIELDS
    return [
        name for name in form_fields if name not in skip and not form_fields[name].disabled and is_settable(child, name)
    ]


def row_data(form, row_prefix: str, values: dict, skip) -> dict:
    """The POST data of one row: every field with the value the page shows for it (``form``: the row's unbound form,
    or the table's empty form for a new row), ``values`` over it. A field rendered with a hidden initial copy (a
    callable default) sends that copy too, so an untouched row reads as unchanged and is not saved again."""
    data = {}
    for name, field in form.fields.items():
        if name in skip or (isinstance(field, forms.FileField) and name not in values):
            continue
        shown = shown_value(form, name)
        if field.show_hidden_initial:
            data.update(_prefixed(f"initial-{row_prefix}", field_data(name, field, shown)))
        data.update(_prefixed(row_prefix, field_data(name, field, values[name] if name in values else shown)))
    return data


def _prefixed(prefix: str, data: dict) -> dict:
    return {f"{prefix}-{key}": value for key, value in data.items()}
