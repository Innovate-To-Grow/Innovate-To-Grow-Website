"""Human-readable text for answer snapshot entries (admin views, exports, search)."""

from datetime import datetime

from django.utils import timezone

from apps.dynamic_forms.services.schema import format_us_phone, resolved_config
from apps.dynamic_forms.services.schema.common.values import format_number

DISPLAY_SEPARATOR = ", "


def _join(parts) -> str:
    return DISPLAY_SEPARATOR.join(str(part) for part in parts if part not in (None, ""))


def _text(value, entry: dict, item: dict | None) -> str:
    return str(value)


def _full_name(value, entry: dict, item: dict | None) -> str:
    return " ".join(str(value.get(key) or "").strip() for key in ("first", "middle", "last") if value.get(key))


def _phone(value, entry: dict, item: dict | None) -> str:
    return format_us_phone(value)


def _number(value, entry: dict, item: dict | None) -> str:
    return format_number(value)


def _choice(value, entry: dict, item: dict | None) -> str:
    labels = entry.get("labels")
    if isinstance(labels, list) and labels:
        return _join(labels)
    return _join(value if isinstance(value, list) else [value])


def _yes_no(value, entry: dict, item: dict | None) -> str:
    return "Yes" if value is True else "No"


def _rating(value, entry: dict, item: dict | None) -> str:
    if item is None:
        return str(value)
    return f"{value} of {resolved_config(item).get('max') or 5}"


def local_datetime_text(value: str) -> str:
    """Format a stored naive local "2026-12-18T15:00" as "2026-12-18 15:00 PST" (site timezone)."""
    naive = datetime.fromisoformat(value)
    zone_name = timezone.make_aware(naive, timezone.get_default_timezone()).tzname()
    return f"{naive.isoformat(sep=' ', timespec='minutes')} {zone_name}".strip()


def _datetime(value, entry: dict, item: dict | None) -> str:
    return local_datetime_text(value)


def _files(value, entry: dict, item: dict | None) -> str:
    names = [file.get("name") for file in entry.get("files") or [] if isinstance(file, dict)]
    if names:
        return _join(names)
    count = len(value) if isinstance(value, list) else 0
    return f"{count} file" if count == 1 else f"{count} files"


def _consent(value, entry: dict, item: dict | None) -> str:
    return "Agreed" if value is True else ""


_FORMATTERS = {
    "full_name": _full_name,
    "phone": _phone,
    "number": _number,
    "single_choice": _choice,
    "dropdown": _choice,
    "checkboxes": _choice,
    "yes_no": _yes_no,
    "rating": _rating,
    "datetime": _datetime,
    "file_upload": _files,
    "consent": _consent,
}


def compute_display(entry: dict, item: dict | None = None) -> str:
    """Display text computed from a snapshot entry (and the item at submission time when available)."""
    value = entry.get("value")
    if value is None:
        return ""
    formatter = _FORMATTERS.get(entry.get("type"), _text)
    try:
        return formatter(value, entry, item)
    except (ArithmeticError, AttributeError, TypeError, ValueError):
        return str(value)  # malformed historic data stays readable instead of breaking a listing


def display_value(snapshot: dict) -> str:
    """The stored display text of a snapshot entry (computed for entries that lack one)."""
    if not isinstance(snapshot, dict):
        return ""
    display = snapshot.get("display")
    return display if isinstance(display, str) else compute_display(snapshot)
