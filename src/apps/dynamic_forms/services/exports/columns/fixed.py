"""The columns every export starts with: identity, timing, version, source and review state of a submission."""

from zoneinfo import ZoneInfo

from apps.dynamic_forms.constants import SourceKind

EXPORT_TIMEZONE = "America/Los_Angeles"
GUEST = "Guest"
FIXED_HEADERS = (
    "Submission ID",
    "Number",
    f"Submitted at ({EXPORT_TIMEZONE})",
    "Form version",
    "Source type",
    "Source page title",
    "Source route",
    "Respondent",
    "Reviewed",
)
FIXED_WIDTHS = (38, 10, 28, 14, 16, 30, 24, 28, 12)


def local_timestamp(value) -> str:
    """ISO 8601 in the export time zone, with its offset ("2026-12-18T15:00:00-08:00")."""
    if value is None:
        return ""
    return value.astimezone(ZoneInfo(EXPORT_TIMEZONE)).isoformat(timespec="seconds")


def _source_type(kind: str) -> str:
    return SourceKind(kind).label if kind in SourceKind.values else ""


def respondent(response) -> str:
    """The account label of a member-linked response; responses not linked to an account are "Guest"."""
    if response.member_ref is None and response.member_id is None:
        return GUEST
    return response.respondent_label or "Member"


def fixed_values(response, version_number) -> list:
    return [
        str(response.pk),
        response.number,
        local_timestamp(response.submitted_at),
        version_number,
        _source_type(response.source_kind),
        response.source_title,
        response.source_route,
        respondent(response),
        "Yes" if response.reviewed else "No",
    ]
