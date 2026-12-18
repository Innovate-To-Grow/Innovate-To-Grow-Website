"""Text helpers for the dynamic forms admin: times in the site time zone (named), short ids, details summaries."""

from django.conf import settings
from django.utils import timezone

EMPTY = "—"


def local_time(value) -> str:
    """``2026-12-18 15:00 PST``: a stored time in the site time zone, with the zone named."""
    if value is None:
        return EMPTY
    return f"{timezone.localtime(value):%Y-%m-%d %H:%M %Z}"


def zone_label() -> str:
    """The site time zone as the admin explains it next to date inputs."""
    now = timezone.localtime(timezone.now())
    return f"{settings.TIME_ZONE} ({now:%Z})"


def short_id(value) -> str:
    return str(value or "")[:8]


def details_summary(details, *, limit: int = 6) -> str:
    """``key: value`` pairs of an audit event's details (ids, counts and field names only), shortened."""
    if not isinstance(details, dict) or not details:
        return EMPTY
    parts = []
    for key in sorted(details)[:limit]:
        value = details[key]
        if isinstance(value, list):
            value = ", ".join(str(entry) for entry in value[:8]) + ("…" if len(value) > 8 else "")
        parts.append(f"{key}: {str(value)[:80]}")
    if len(details) > limit:
        parts.append("…")
    return "; ".join(parts)
