"""Ordinary profile edits behind an account step-up grant (``step_up``): names, organization and job title only.

Nothing else on the account is reachable here: no email or phone, subscription, password, staff flag or any other
attribute. The caller states the values it showed the member (``expected``); a mismatch with the stored account is a
conflict, never a silent overwrite.
"""

from __future__ import annotations

import logging

from django.contrib.admin.models import CHANGE, LogEntry
from django.db import transaction
from django.utils import timezone

from .step_up import check_step_up_grant

logger = logging.getLogger(__name__)

# Member field -> (max length, may be blank, label used in the admin history). Mirrors ProfileSerializer.
PROFILE_FIELDS = {
    "first_name": (150, False, "first name"),
    "middle_name": (255, True, "middle name"),
    "last_name": (150, False, "last name"),
    "organization": (255, True, "organization"),
    "title": (255, True, "job title"),
}
UNSUPPORTED_FIELD = "Only first name, middle name, last name, organization and job title can be updated here."
EXPECTED_MISSING = "Include the current value of every field you change."


class ProfileConflict(Exception):
    """The account changed since the caller read it; ``current`` holds the stored values of every editable field."""

    def __init__(self, current: dict):
        super().__init__("The account changed since these values were read.")
        self.current = current


class ProfileUpdateInvalid(Exception):
    """The request is malformed or a value fails validation; ``errors`` maps a field (or key) to messages."""

    def __init__(self, errors: dict):
        super().__init__("Invalid profile update.")
        self.errors = errors


def current_profile(member) -> dict:
    """The stored value of every editable field ("" for empty)."""
    return {field: getattr(member, field) or "" for field in PROFILE_FIELDS}


def _clean_value(field: str, value) -> tuple[str, str]:
    """(cleaned value, error message or "")."""
    max_length, blank_ok, _label = PROFILE_FIELDS[field]
    if value is None:
        value = ""
    if not isinstance(value, str):
        return "", "Not a valid string."
    value = value.strip()
    if "\x00" in value:
        return "", "Null characters are not allowed."
    if any("\ud800" <= char <= "\udfff" for char in value):
        # Like DRF's CharField: a lone surrogate cannot be stored as UTF-8 (PostgreSQL would answer a 500).
        return "", "Surrogate characters are not allowed."
    if not value and not blank_ok:
        return "", "This field may not be blank."
    if len(value) > max_length:
        return "", f"Ensure this field has no more than {max_length} characters."
    return value, ""


def _validated(changes, expected) -> tuple[dict, dict]:
    """The cleaned ``changes`` and ``expected``; raises ``ProfileUpdateInvalid``."""
    if not isinstance(changes, dict) or not changes:
        raise ProfileUpdateInvalid({"changes": ["Provide at least one field to update."]})
    expected = {} if expected is None else expected
    if not isinstance(expected, dict):
        raise ProfileUpdateInvalid({"expected": ["Must be an object of field values."]})
    if not set(changes) <= set(PROFILE_FIELDS) or not set(expected) <= set(PROFILE_FIELDS):
        raise ProfileUpdateInvalid({"changes": [UNSUPPORTED_FIELD]})
    if not set(changes) <= set(expected):
        raise ProfileUpdateInvalid({"expected": [EXPECTED_MISSING]})
    errors, cleaned = {}, {}
    for field, value in changes.items():
        cleaned[field], error = _clean_value(field, value)
        if error:
            errors[field] = [error]
    if errors:
        raise ProfileUpdateInvalid(errors)
    seen = {}
    for field, value in expected.items():
        if value is not None and not isinstance(value, str):
            raise ProfileUpdateInvalid({"expected": ["Must be an object of field values."]})
        seen[field] = value or ""
    return cleaned, seen


def apply_verified_profile_update(*, member, session_id: str, secret, changes, expected):
    """Write allowlisted profile ``changes`` for ``member`` authorized by a step-up grant; returns the saved Member.

    Raises ``StepUpRequired`` (no live grant for this member), ``ProfileUpdateInvalid`` (400) or ``ProfileConflict``
    (an ``expected`` value no longer matches the account). The member row is locked for the check and the write, and
    the change is recorded in the member's admin history.
    """
    from apps.authn.models import Member

    with transaction.atomic():
        grant = check_step_up_grant(member, secret, session_id=session_id, for_update=True)
        cleaned, seen = _validated(changes, expected)
        locked = Member.objects.select_for_update().get(pk=member.pk)
        current = current_profile(locked)
        if any(current[field] != value for field, value in seen.items()):
            raise ProfileConflict(current)
        changed = [field for field, value in cleaned.items() if current[field] != value]
        if changed:
            for field in changed:
                setattr(locked, field, cleaned[field])
            locked.save(update_fields=[*changed, "updated_at"])
            _log_change(locked, changed)
        grant.last_used_at = timezone.now()
        grant.save(update_fields=["last_used_at", "updated_at"])
    return locked


def _log_change(member, changed: list[str]) -> None:
    labels = ", ".join(PROFILE_FIELDS[field][2] for field in changed)
    LogEntry.objects.log_actions(
        user_id=member.pk,
        queryset=[member],
        action_flag=CHANGE,
        change_message=f"Updated {labels} after a verified identity check.",
        single_object=True,
    )
    # Ids and field names only: values stay out of the application log.
    logger.info("Member %s updated %s after a verified identity check", member.pk, ",".join(changed))
