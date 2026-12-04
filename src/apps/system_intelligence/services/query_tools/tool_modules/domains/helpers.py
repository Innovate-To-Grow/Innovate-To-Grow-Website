"""Database query tools for AI chat Bedrock tool-use integration."""

import json
import logging
from datetime import datetime, time, timedelta

from django.utils import timezone
from django.utils.dateparse import parse_date

from apps.core.services.db_tools.safe_orm.constants import MAX_ROWS

logger = logging.getLogger("apps.system_intelligence.services.query_tools.tool_modules.helpers")

MAX_RESULT_CHARS = 4000


def _truncate(text, limit=MAX_RESULT_CHARS):
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... (truncated, {len(text)} total chars)"


def _serialize_rows(qs, fields, limit=MAX_ROWS, *, fallback_fields=None):
    """Serialize a queryset to a JSON-ish string."""
    rows = list(qs.values(*fields)[:limit])
    for row in rows:
        for field, fallback_field in (fallback_fields or {}).items():
            if row.get(field) is None:
                row[field] = row.get(fallback_field)
        for k, v in row.items():
            if isinstance(v, datetime):
                row[k] = v.isoformat()
            elif hasattr(v, "hex"):
                row[k] = str(v)
    count = qs.count()
    header = f"Showing {min(count, limit)} of {count} result(s).\n"
    return _truncate(header + json.dumps(rows, indent=2, default=str))


def datetime_range_filters(field, date_from=None, date_to=None) -> dict:
    """ORM filters on a DateTimeField for the tools' ``date_from``/``date_to``, both days included, in site time.

    The tools document both bounds as YYYY-MM-DD. A bare date compared with a DateTimeField means midnight, so
    ``__lte`` on the last day kept only rows stamped at exactly midnight; a bare date now covers its whole day. Any
    other value (a full timestamp) is compared as given.
    """
    filters = {}
    if date_from:
        filters[f"{field}__gte"] = _day_start(date_from) or date_from
    if date_to:
        day_after = _day_start(date_to, days=1)
        if day_after is None:
            filters[f"{field}__lte"] = date_to
        else:
            filters[f"{field}__lt"] = day_after
    return filters


def _day_start(value, *, days=0):
    """Midnight in the site's time zone at the start of a YYYY-MM-DD day plus *days*; ``None`` for anything else."""
    try:
        day = parse_date(str(value))
    except ValueError:
        return None
    if day is None:
        return None
    return timezone.make_aware(datetime.combine(day + timedelta(days=days), time.min))
