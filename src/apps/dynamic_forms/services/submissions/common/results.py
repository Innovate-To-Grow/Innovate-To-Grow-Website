"""What a stored response looks like to its respondent: the submit result, the edit window, the limit key and the
respondent label snapshot."""

import hashlib

from django.utils import timezone

from apps.dynamic_forms.constants import ResponseStatus
from apps.dynamic_forms.services.answers import respondent_name
from apps.dynamic_forms.services.lifecycle import effective_status
from apps.dynamic_forms.services.schema import us_phone_e164

from .versions import iso, version_settings

LABEL_MAX_LENGTH = 300


def confirmation(settings: dict) -> dict:
    stored = settings.get("confirmation") if isinstance(settings.get("confirmation"), dict) else {}
    return {
        "type": stored.get("type") or "message",
        "message": stored.get("message") or "",
        "redirect_url": stored.get("redirect_url") or "",
    }


def result_body(form, response) -> dict:
    """Compute the available actions under the form lock, including the response just saved in the count."""
    settings = version_settings(response.version)
    current = settings if response.version_id == form.published_version_id else version_settings(form.published_version)
    form_open, editable = response_availability(form, response, current)
    return {
        "id": str(response.pk),
        "number": response.number,
        "submitted_at": iso(response.submitted_at),
        "confirmation": confirmation(settings),
        "form_open": form_open,
        "editable_until": iso(response.edit_until) if editable else None,
    }


def _within_edit_window(response, current_settings: dict, now) -> bool:
    return (
        response.status == ResponseStatus.SUBMITTED
        and response.edit_until is not None
        and now < response.edit_until
        and current_settings.get("allow_response_editing") is True
    )


def response_availability(form, response, current_settings: dict) -> tuple[bool, bool]:
    """Read both form and edit availability at the same instant, with one capacity check."""
    now = timezone.now()
    form_open = effective_status(form, now=now).is_open
    return form_open, form_open and _within_edit_window(response, current_settings, now)


def can_edit(form, response, current_settings: dict, *, now=None) -> bool:
    """A submitted response can be edited while the CURRENT version allows editing, its window is still open and
    the form is open (DESIGN 5.4)."""
    now = now or timezone.now()
    return _within_edit_window(response, current_settings, now) and effective_status(form, now=now).is_open


def limit_key(settings: dict, *, member, values: dict) -> str | None:
    """The submission-limit key of a response: ``member:<uuid>``, ``email:<sha256>`` or ``phone:<sha256 of E.164>``.

    ``None`` for ``multiple`` (and when the limit field is unanswered, which validation already refuses)."""
    limit = settings.get("submission_limit") if isinstance(settings.get("submission_limit"), dict) else {}
    mode = limit.get("mode")
    if mode == "one_per_account":
        return f"member:{member.pk}" if member is not None else None
    if mode not in ("one_per_email", "one_per_phone"):
        return None
    value = values.get(limit.get("field_id"))
    if not isinstance(value, str) or not value:
        return None
    if mode == "one_per_email":
        return f"email:{hashlib.sha256(value.lower().encode()).hexdigest()}"
    return f"phone:{hashlib.sha256(us_phone_e164(value).encode()).hexdigest()}"


def respondent_label(document: dict, *, linked_member=None) -> str:
    """The member's full name on linked responses; else the first name answer; else "Guest" (DESIGN 11)."""
    label = ""
    if linked_member is not None:
        label = (linked_member.get_full_name() or "").strip()
    return (label or respondent_name(document))[:LABEL_MAX_LENGTH]
