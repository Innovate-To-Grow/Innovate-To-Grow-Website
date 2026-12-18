"""Read-only displays on the builder page's Settings tab: the form's live status and, for users who cannot edit the
draft, a plain-text summary of the draft's response settings."""

from django.utils.html import format_html, format_html_join
from unfold.decorators import display

from ...constants import StatusReason
from ...services.lifecycle import effective_status
from ...services.schema import default_settings
from ..common import EMPTY, local_time
from .draft_fields import CONFIRMATION_CHOICES, LIMIT_CHOICES

REASONS = dict(StatusReason.choices)


def _rows(rows) -> str:
    return format_html_join("", "<div><strong>{}</strong>: {}</div>", rows)


def settings_rows(settings) -> list[tuple[str, str]]:
    """``(label, value)`` lines describing a draft settings document (DESIGN 3.4) in plain words."""
    merged = default_settings()
    if isinstance(settings, dict):
        merged.update({key: value for key, value in settings.items() if key in merged})
    limit = merged["submission_limit"] if isinstance(merged["submission_limit"], dict) else {}
    confirmation = merged["confirmation"] if isinstance(merged["confirmation"], dict) else {}
    limit_label = dict(LIMIT_CHOICES).get(limit.get("mode"), str(limit.get("mode") or EMPTY))
    if limit.get("field_id"):
        limit_label = f"{limit_label} (question {limit['field_id']})"
    after = dict(CONFIRMATION_CHOICES).get(confirmation.get("type"), EMPTY)
    detail = confirmation.get("redirect_url") if confirmation.get("type") == "redirect" else confirmation.get("message")
    return [
        ("Submission limit", limit_label),
        ("After submitting", f"{after}: {detail}" if detail else after),
        ("Save and resume", "Yes" if merged["allow_save_resume"] is True else "No"),
        ("Response editing", "Yes" if merged["allow_response_editing"] is True else "No"),
        ("Editing window", f"{merged['edit_window_hours']} hours"),
        ("Total upload size per response", f"{merged['max_total_upload_mb']} MB"),
    ]


class FormDisplaysMixin:
    @display(description="Current status")
    def status_summary(self, obj):
        availability = effective_status(obj, submitted_count=getattr(obj, "submitted_count", None))
        reason = REASONS.get(availability.reason, "") if availability.reason else ""
        status = f"{availability.label} ({reason})" if reason and reason != availability.label else availability.label
        version = obj.published_version
        rows = [
            ("Status", status),
            (
                "Published version",
                f"Version {version.number}, {local_time(version.published_at)}" if version else EMPTY,
            ),
            ("First published", local_time(obj.first_published_at)),
        ]
        if obj.closed_at:
            rows.append(("Closed", local_time(obj.closed_at)))
        if obj.archived_at:
            rows.append(("Archived", local_time(obj.archived_at)))
        rows.append(("Draft revision", str(obj.draft_revision)))
        return _rows(rows)

    @display(description="Responses and confirmation")
    def draft_settings_summary(self, obj):
        return format_html("{}", _rows(settings_rows(obj.draft_settings)))
