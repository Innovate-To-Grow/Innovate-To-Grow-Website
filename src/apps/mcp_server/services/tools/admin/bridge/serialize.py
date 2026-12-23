"""Records as tool output: only safe fields, related rows as pks, and a link to the record in I2G Admin.

Serialization starts from safe_orm's ``serialize_model_instance`` (the shared read rules) and adds what an admin
change page shows beside the form: many-to-many selections and inline children. Inline children are listed only for
models MCP may read; a link lets the user check the record in I2G Admin themselves.
"""

import os

from django.contrib.admin.utils import quote
from django.forms.models import _get_foreign_key
from django.urls import NoReverseMatch, reverse

from apps.cms.models.media import IMAGE_ASSET_EXTENSIONS
from apps.core.services.db_tools.safe_orm import record_repr, serialize_model_instance

from ....oauth.urls import issuer
from ..related.formsets import editable_fields, inline_permissions
from ..related.visibility import visible_columns, visible_names
from .exposure import is_exposed_target
from .fields import field_value, not_secret_values, safe_field_map, safe_m2m_fields

MAX_INLINE_ROWS = 50
MAX_M2M_PKS = 200
# A CMS asset's file column stays hidden (safe_orm denies file fields), but its public URL is what a CMS block
# links to, so asset records show it with the file type; the size costs a storage request, so only get_record has it.
ASSET_LABEL = "cms.cmsasset"
ASSET_FIELDS = ("public_url", "extension", "is_image")


def record_data(obj, ma=None, request=None) -> dict:
    """Every safe concrete field of ``obj`` (foreign keys as ``<name>_id``)."""
    data = serialize_model_instance(obj, write=False)
    data.pop("__repr__", None)
    data.update(not_secret_values(obj))
    if ma is not None:
        visible = visible_columns(ma, request, obj)
        return {k: v for k, v in data.items() if k in visible}
    return data


def record_row(obj, names: list[str]) -> dict:
    """A search result row: pk, text, the chosen safe fields and the model's computed fields."""
    fields = safe_field_map(type(obj))
    row = {"pk": str(obj.pk), "repr": record_repr(obj)}
    for name in names:
        row[name] = field_value(obj, fields[name])
    row.update(computed_data(obj))
    return row


def computed_fields(model) -> list[str]:
    """The values records of ``model`` show beside their fields (not columns, so neither filters nor ``fields``)."""
    return [*ASSET_FIELDS, "size (get_record only)"] if model._meta.label_lower == ASSET_LABEL else []


def computed_data(obj, *, size: bool = False) -> dict:
    """``obj``'s computed values (a CMS asset's public URL and file type, with ``size`` also its size in bytes)."""
    if obj._meta.label_lower != ASSET_LABEL:
        return {}
    extension = os.path.splitext(obj.file.name if obj.file else "")[1].lstrip(".").lower()
    data = {"public_url": obj.public_url, "extension": extension, "is_image": extension in IMAGE_ASSET_EXTENSIONS}
    if size:
        data["size"] = _file_size(obj)
    return data


def _file_size(obj) -> int | None:
    try:
        return obj.file.size if obj.file else None
    except Exception:
        return None  # a missing file or a storage error (S3's ClientError is no OSError) only hides the size


def m2m_data(obj, ma=None, request=None, *, offset=0, remaining=None) -> dict:
    """One page per visible relation. Report the next offset without fetching all selected records."""
    data = {}
    for field in safe_m2m_fields(type(obj)):
        if ma is not None and field.name not in visible_names(ma, request, obj):
            continue
        end = offset + MAX_M2M_PKS
        pks = list(getattr(obj, field.name).order_by("pk").values_list("pk", flat=True)[offset : end + 1])
        data[field.name] = [str(pk) for pk in pks[:MAX_M2M_PKS]]
        if remaining is not None and len(pks) > MAX_M2M_PKS:
            remaining[field.name] = end
    return data


def admin_url(obj) -> str | None:
    opts = obj._meta
    try:
        path = reverse(f"admin:{opts.app_label}_{opts.model_name}_change", args=[quote(obj.pk)])
    except NoReverseMatch:
        return None
    return issuer() + path


def inline_data(model_admin, request, obj, *, offset=0, limit=MAX_INLINE_ROWS) -> list[dict]:
    """Each readable inline's children of ``obj`` (one page, visible fields), as the change page lists them."""
    inlines = []
    for inline in model_admin.get_inline_instances(request, obj):
        child_model = inline.model
        if not is_exposed_target(child_model) or not inline.has_view_or_change_permission(request, obj):
            continue
        try:
            fk = _get_foreign_key(type(obj), child_model, fk_name=inline.fk_name)
        except ValueError:
            continue  # a generic or custom inline with no plain foreign key to the parent
        order = inline.get_ordering(request) or child_model._meta.ordering or []
        queryset = inline.get_queryset(request).filter(**{fk.name: obj.pk}).order_by(*order, "pk")
        total = queryset.count()
        visible = visible_columns(inline, request, obj) | {fk.attname}
        cls = inline.get_formset(request, obj)
        may_change = (
            model_admin.has_change_permission(request, obj) and inline_permissions(inline, cls, request, obj)["change"]
        )
        inlines.append(
            {
                "model": child_model._meta.label,
                "count": total,
                "rows": [
                    {
                        "pk": str(row.pk),
                        "repr": record_repr(row),
                        "editable_fields": editable_fields(cls, row) if may_change else [],
                        **{k: v for k, v in record_data(row).items() if k in visible},
                    }
                    for row in queryset[offset : offset + limit]
                ],
                "truncated": total > offset + limit,
                "next_offset": offset + limit if total > offset + limit else None,
            }
        )
    return inlines
