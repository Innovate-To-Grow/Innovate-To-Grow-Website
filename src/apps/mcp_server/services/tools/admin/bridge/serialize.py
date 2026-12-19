"""Records as tool output: only safe fields, related rows as pks, and a link to the record in I2G Admin.

Serialization starts from safe_orm's ``serialize_model_instance`` (the shared read rules) and adds what an admin
change page shows beside the form: many-to-many selections and inline children. Inline children are listed only for
models MCP may read; a link lets the user check the record in I2G Admin themselves.
"""

from django.contrib.admin.utils import quote
from django.forms.models import _get_foreign_key
from django.urls import NoReverseMatch, reverse

from apps.core.services.db_tools.safe_orm import record_repr, serialize_model_instance

from ....oauth.urls import issuer
from .exposure import is_exposed_target
from .fields import field_value, safe_field_map, safe_m2m_fields

MAX_INLINE_ROWS = 50
MAX_M2M_PKS = 200


def record_data(obj) -> dict:
    """Every safe concrete field of ``obj`` (foreign keys as ``<name>_id``)."""
    data = serialize_model_instance(obj, write=False)
    data.pop("__repr__", None)
    return data


def record_row(obj, names: list[str]) -> dict:
    """A search result row: pk, text and the chosen safe fields."""
    fields = safe_field_map(type(obj))
    row = {"pk": str(obj.pk), "repr": record_repr(obj)}
    for name in names:
        row[name] = field_value(obj, fields[name])
    return row


def m2m_data(obj) -> dict:
    """Safe many-to-many selections as pk lists (capped)."""
    data = {}
    for field in safe_m2m_fields(type(obj)):
        pks = getattr(obj, field.name).values_list("pk", flat=True)[:MAX_M2M_PKS]
        data[field.name] = [str(pk) for pk in pks]
    return data


def admin_url(obj) -> str | None:
    opts = obj._meta
    try:
        path = reverse(f"admin:{opts.app_label}_{opts.model_name}_change", args=[quote(obj.pk)])
    except NoReverseMatch:
        return None
    return issuer() + path


def inline_data(model_admin, request, obj) -> list[dict]:
    """Each readable inline's children of ``obj`` (first 50, safe fields), as the change page lists them."""
    inlines = []
    for inline in model_admin.get_inline_instances(request, obj):
        child_model = inline.model
        if not is_exposed_target(child_model):
            continue
        try:
            fk = _get_foreign_key(type(obj), child_model, fk_name=inline.fk_name)
        except ValueError:
            continue  # a generic or custom inline with no plain foreign key to the parent
        queryset = inline.get_queryset(request).filter(**{fk.name: obj.pk}).order_by(*_ordering(child_model))
        total = queryset.count()
        inlines.append(
            {
                "model": child_model._meta.label,
                "count": total,
                "rows": [
                    {"pk": str(row.pk), "repr": record_repr(row), **record_data(row)}
                    for row in queryset[:MAX_INLINE_ROWS]
                ],
                "truncated": total > MAX_INLINE_ROWS,
            }
        )
    return inlines


def _ordering(model) -> list[str]:
    ordering = list(model._meta.ordering or [])
    return [*ordering, "pk"]
