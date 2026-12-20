"""The draft's versioned settings (DESIGN 3.4) as ordinary fields on the builder's Settings tab, and the posted
question list (the builder's hidden ``draft_schema`` textarea).

The fields are flattened (``limit_mode``, ``confirmation_type``...) and rebuilt into the ``draft_settings`` document
on save; the schema validators' errors (keyed by setting name) are put back on the matching field.
"""

import json

from django import forms
from unfold.widgets import (
    UnfoldAdminIntegerFieldWidget,
    UnfoldAdminSelectWidget,
    UnfoldAdminTextareaWidget,
    UnfoldAdminTextInputWidget,
    UnfoldBooleanSwitchWidget,
)

from ...services.schema import default_settings

MAX_SCHEMA_CHARS = 1_000_000
SCHEMA_UNREADABLE = "The questions could not be read. Reload the page and try again."

LIMIT_CHOICES = (
    ("multiple", "Allow multiple responses"),
    ("one_per_account", "One response per account"),
    ("one_per_email", "One response per verified email address"),
    ("one_per_phone", "One response per verified phone number"),
)
CONFIRMATION_CHOICES = (("message", "Show a message"), ("redirect", "Redirect to a page"))

SETTINGS_FIELDS = (
    "limit_mode",
    "limit_field_id",
    "confirmation_type",
    "confirmation_message",
    "redirect_url",
    "allow_save_resume",
    "allow_response_editing",
    "edit_window_hours",
    "max_total_upload_mb",
)
_PLAIN_ERROR_FIELDS = ("allow_save_resume", "allow_response_editing", "edit_window_hours", "max_total_upload_mb")


_TEXT = {"widget": UnfoldAdminTextInputWidget}


class DraftSettingsFields(forms.Form):
    """The settings fields, declared once; the builder page's form inherits them."""

    limit_mode = forms.ChoiceField(label="Submission limit", choices=LIMIT_CHOICES, widget=UnfoldAdminSelectWidget)
    limit_field_id = forms.ChoiceField(
        label="Question that identifies each respondent",
        required=False,
        widget=UnfoldAdminSelectWidget,
        help_text="For one response per email address or phone number: a required question with verification "
        "required. Save the form after adding that question to choose it here.",
    )
    confirmation_type = forms.ChoiceField(
        label="After submitting", choices=CONFIRMATION_CHOICES, widget=UnfoldAdminSelectWidget
    )
    confirmation_message = forms.CharField(
        label="Confirmation message", required=False, widget=UnfoldAdminTextareaWidget(attrs={"rows": 3})
    )
    redirect_url = forms.CharField(
        label="Redirect URL",
        required=False,
        max_length=500,
        help_text="A page of this site (/thank-you) or an https:// address.",
        **_TEXT,
    )
    allow_save_resume = forms.BooleanField(
        label="Let signed-in respondents save and resume", required=False, widget=UnfoldBooleanSwitchWidget
    )
    allow_response_editing = forms.BooleanField(
        label="Let signed-in respondents edit their response", required=False, widget=UnfoldBooleanSwitchWidget
    )
    edit_window_hours = forms.IntegerField(
        label="Editing window (hours)", min_value=1, max_value=2160, widget=UnfoldAdminIntegerFieldWidget
    )
    max_total_upload_mb = forms.IntegerField(
        label="Total upload size per response (MB)", min_value=1, max_value=100, widget=UnfoldAdminIntegerFieldWidget
    )


def initial_from_settings(settings) -> dict:
    """Field initials from a stored ``draft_settings`` document (defaults for anything missing)."""
    merged = default_settings()
    for key, value in (settings if isinstance(settings, dict) else {}).items():
        if key in merged:
            merged[key] = value
    limit = merged["submission_limit"] if isinstance(merged["submission_limit"], dict) else {}
    confirmation = merged["confirmation"] if isinstance(merged["confirmation"], dict) else {}
    return {
        "limit_mode": limit.get("mode") or "multiple",
        "limit_field_id": limit.get("field_id") or "",
        "confirmation_type": confirmation.get("type") or "message",
        "confirmation_message": confirmation.get("message") or "",
        "redirect_url": confirmation.get("redirect_url") or "",
        "allow_save_resume": merged["allow_save_resume"] is True,
        "allow_response_editing": merged["allow_response_editing"] is True,
        "edit_window_hours": merged["edit_window_hours"],
        "max_total_upload_mb": merged["max_total_upload_mb"],
    }


def settings_from_cleaned(cleaned: dict) -> dict:
    """The ``draft_settings`` document from the cleaned fields."""
    mode = cleaned.get("limit_mode") or "multiple"
    return {
        "submission_limit": {"mode": mode, "field_id": cleaned.get("limit_field_id") or None},
        "confirmation": {
            "type": cleaned.get("confirmation_type") or "message",
            "message": cleaned.get("confirmation_message") or "",
            "redirect_url": cleaned.get("redirect_url") or "",
        },
        "allow_save_resume": bool(cleaned.get("allow_save_resume")),
        "allow_response_editing": bool(cleaned.get("allow_response_editing")),
        "edit_window_hours": cleaned.get("edit_window_hours"),
        "max_total_upload_mb": cleaned.get("max_total_upload_mb"),
    }


def limit_field_choices(items) -> list[tuple[str, str]]:
    """The email and phone questions a per-respondent limit can use."""
    choices = [("", "—")]
    for item in items or []:
        if isinstance(item, dict) and item.get("type") in ("email", "phone") and isinstance(item.get("id"), str):
            label = str(item.get("label") or item["id"])[:80]
            choices.append((item["id"], f"{label} ({item['type']})"))
    return choices


def error_field(key: str, cleaned: dict) -> str | None:
    """The settings field a validator error keyed ``key`` belongs on (``None``: a form-wide error)."""
    if key == "submission_limit":
        return "limit_mode"
    if key == "confirmation":
        return "redirect_url" if cleaned.get("confirmation_type") == "redirect" else "confirmation_message"
    return key if key in _PLAIN_ERROR_FIELDS else None


def parse_schema(raw) -> tuple[list | None, str | None]:
    """``(items, None)`` from the posted ``{"items": [...]}`` JSON, or ``(None, message)``."""
    if not isinstance(raw, str) or not raw.strip() or len(raw) > MAX_SCHEMA_CHARS:
        return None, SCHEMA_UNREADABLE
    try:
        data = json.loads(raw)
    except ValueError:
        return None, SCHEMA_UNREADABLE
    if isinstance(data, dict) and isinstance(data.get("items", []), list):
        return data.get("items", []), None
    return None, SCHEMA_UNREADABLE


def stored_items(form) -> list:
    schema = form.draft_schema if isinstance(form.draft_schema, dict) else {}
    items = schema.get("items")
    return items if isinstance(items, list) else []
