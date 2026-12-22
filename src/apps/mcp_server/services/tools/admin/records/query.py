"""Validating ``search_records`` filters, ordering and fields against the safe field names and the admin.

A filter key must name a readable field with at most one safe lookup (safe_orm's ``validate_query_key``: no
traversal into related models, no regex), and the ModelAdmin must allow it (``lookup_allowed``, which refuses
secret-looking fields as a changelist URL would). Values are typed by lookup so a JSON list cannot slip into an
``exact`` match.
"""

from apps.core.services.db_tools.safe_orm import field_output_name, validate_query_key, validate_selected_fields

from ...core import ToolError
from ..bridge.fields import output_names, safe_field_map
from ..related.visibility import visible_columns

MAX_IN_VALUES = 100
DEFAULT_FIELD_COUNT = 8
_SCALARS = (str, int, float, bool)


def parse_filters(model, model_admin, request, filters: dict) -> dict:
    """``filters`` as ``QuerySet.filter`` keyword arguments, or ToolError naming the first bad key or value."""
    visible = visible_columns(model_admin, request)
    safe = {k for k, field in safe_field_map(model).items() if field_output_name(field) in visible}
    return validate_filters(model_admin, request, filters, safe)


def validate_filters(model_admin, request, filters, safe):
    """Also used for explicit projections of protected models. Never accept caller-selected ORM paths."""
    clean = {}
    for key, value in filters.items():
        validate_query_key(key, safe)
        if key.startswith("-"):
            raise ToolError(f"Filter '{key}' cannot start with '-'.")
        lookup = key.split("__", 1)[1] if "__" in key else "exact"
        clean[key] = _filter_value(key, lookup, value)
        shown = ",".join(str(v) for v in clean[key]) if isinstance(clean[key], list) else str(clean[key])
        if not model_admin.lookup_allowed(key, shown, request):
            raise ToolError(f"I2G Admin does not allow filtering on '{key}'.")
    return clean


def _filter_value(key: str, lookup: str, value):
    if lookup == "in":
        if not isinstance(value, list) or not 0 < len(value) <= MAX_IN_VALUES or not _all_scalars(value):
            raise ToolError(f"'{key}' takes a list of 1 to {MAX_IN_VALUES} values.")
        return value
    if lookup == "range":
        if not isinstance(value, list) or len(value) != 2 or not _all_scalars(value):
            raise ToolError(f"'{key}' takes a list of two values [low, high].")
        return value
    if lookup == "isnull":
        if not isinstance(value, bool):
            raise ToolError(f"'{key}' takes true or false.")
        return value
    if value is not None and not isinstance(value, _SCALARS):
        raise ToolError(f"'{key}' takes a single value (use __in for a list).")
    return value


def _all_scalars(values: list) -> bool:
    return all(isinstance(item, _SCALARS) for item in values)


def parse_ordering(model, model_admin, request, ordering: list | None, *, columns=None) -> list:
    """The order to list records in: the given fields (``-`` for descending) or the admin's, tie-broken by pk."""
    if ordering:
        if columns is None:
            visible = visible_columns(model_admin, request)
            columns = {k for k, field in safe_field_map(model).items() if field_output_name(field) in visible}
        safe = set(columns) | {"pk"}
        for item in ordering:
            bare = item[1:] if isinstance(item, str) and item.startswith("-") else item
            if not isinstance(bare, str) or bare not in safe:
                raise ToolError(f"Cannot order by '{item}'. Order by one of: {', '.join(sorted(safe))}.")
        order = list(ordering)
    else:
        order = list(model_admin.get_ordering(request) or model._meta.ordering or [])
    if not any(item in ("pk", "-pk", model._meta.pk.name, "-" + model._meta.pk.name) for item in order):
        order.append("pk")
    return order


def selected_fields(model, model_admin, request, fields: list | None) -> list[str]:
    """The fields each result shows: the requested ones, else the admin's list columns that are safe fields."""
    names = output_names(model)
    if fields is not None:
        return validate_selected_fields(fields, set(names))
    mapping = safe_field_map(model)
    chosen = []
    for item in model_admin.get_list_display(request) or []:
        field = mapping.get(item) if isinstance(item, str) else None
        if field is not None and field_output_name(field) not in chosen:
            chosen.append(field_output_name(field))
    return chosen or names[:DEFAULT_FIELD_COUNT]
