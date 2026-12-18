"""Freeze an export's selection when it is requested.

"all" is every submitted response of the form at that moment; "selected" and "filtered" are the ids the admin
sent, kept only when they are submitted responses of this form. Responses submitted later are never added, so the
file always matches what the admin chose.
"""

import uuid

from apps.dynamic_forms.constants import ExportScope, ResponseStatus
from apps.dynamic_forms.models import DynamicFormResponse

ID_CHUNK = 500
MAX_SUMMARY_KEYS = 20
MAX_SUMMARY_KEY_CHARS = 60
MAX_SUMMARY_TEXT_CHARS = 200
MAX_SUMMARY_LIST_ITEMS = 20
# The admin changelist's search parameter (``django.contrib.admin.views.main.SEARCH_VAR``).
SEARCH_KEY = "q"
NO_RESPONSES = "This form has no submitted responses to export."
NOTHING_SELECTED = "Select at least one response to export."
NONE_EXPORTABLE = "None of the selected responses can be exported."


def _parse_ids(values) -> list[uuid.UUID]:
    if isinstance(values, str | bytes) or values is None:
        values = [values] if values else []
    ids, seen = [], set()
    for value in values:
        try:
            parsed = uuid.UUID(str(value).strip())
        except ValueError:
            continue
        if parsed not in seen:
            seen.add(parsed)
            ids.append(parsed)
    return ids


def _ordered(rows) -> list[str]:
    return [str(pk) for pk, _number in sorted(rows, key=lambda row: (row[1] is None, row[1] or 0, str(row[0])))]


def freeze_response_ids(form, scope: str, response_ids=None) -> list[str]:
    """The response ids to export, in submission-number order. Raises ``ValueError`` when there are none."""
    submitted = DynamicFormResponse.objects.filter(form_id=form.pk, status=ResponseStatus.SUBMITTED)
    if scope == ExportScope.ALL:
        frozen = _ordered(submitted.values_list("pk", "number"))
        if not frozen:
            raise ValueError(NO_RESPONSES)
        return frozen
    requested = _parse_ids(response_ids)
    if not requested:
        raise ValueError(NOTHING_SELECTED)
    rows = []
    for start in range(0, len(requested), ID_CHUNK):
        rows.extend(submitted.filter(pk__in=requested[start : start + ID_CHUNK]).values_list("pk", "number"))
    if not rows:
        raise ValueError(NONE_EXPORTABLE)
    return _ordered(rows)


def _summary_value(value):
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, list | tuple):
        return [_summary_value(item) for item in list(value)[:MAX_SUMMARY_LIST_ITEMS] if not isinstance(item, dict)]
    return str(value)[:MAX_SUMMARY_TEXT_CHARS]


def clean_filter_summary(summary) -> dict:
    """A small, flat copy of the admin's filter description. The list's search text may quote answers, so it is
    never kept: a ``q`` entry only records that a search was applied."""
    if not isinstance(summary, dict):
        return {}
    cleaned = {}
    for key, value in list(summary.items())[:MAX_SUMMARY_KEYS]:
        if isinstance(value, dict):
            continue
        if str(key) == SEARCH_KEY:
            cleaned["search"] = "applied" if value else ""
            continue
        cleaned[str(key)[:MAX_SUMMARY_KEY_CHARS]] = _summary_value(value)
    return cleaned
