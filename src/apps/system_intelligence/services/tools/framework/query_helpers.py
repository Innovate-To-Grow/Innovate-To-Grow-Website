from typing import Any

from django.db.models import QuerySet

from apps.system_intelligence.services.actions.engine.exceptions import ActionRequestError
from apps.system_intelligence.services.actions.engine.utils import json_safe
from apps.system_intelligence.services.query_tools.tool_modules.domains.helpers import MAX_ROWS, datetime_range_filters


def bounded_limit(limit: int | None = None, *, default: int = 20) -> int:
    try:
        value = int(limit or default)
    except (TypeError, ValueError):
        value = default
    return max(1, min(value, MAX_ROWS))


def queryset_payload(qs: QuerySet, fields: list[str], *, limit: int | None = None) -> dict[str, Any]:
    row_limit = bounded_limit(limit)
    rows = list(qs.values(*fields)[:row_limit])
    return {"shown": len(rows), "total": qs.count(), "rows": json_safe(rows)}


def object_payload(obj, fields: list[str]) -> dict[str, Any]:
    data = {}
    for field in fields:
        data[field] = getattr(obj, field)
    data["__repr__"] = str(obj)
    return json_safe(data)


def require_one(qs: QuerySet, label: str):
    obj = qs.first()
    if obj is None:
        raise ActionRequestError(f"{label} was not found.")
    return obj


def apply_date_range(qs: QuerySet, field: str, date_from: str | None = None, date_to: str | None = None) -> QuerySet:
    """Filter a DateTimeField *field* to the days from *date_from* to *date_to*, both included."""
    return qs.filter(**datetime_range_filters(field, date_from, date_to))
