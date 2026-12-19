"""Destination normalization a challenge and its send must agree on, byte for byte.

A protected send is bound to ``destination_normalized``: the challenge endpoint derives it from the challenge body
and the sending view derives it again from its own validated input, and any difference answers
``verification_context_mismatch``. Operations whose sending view lives outside authn call the same helper here.
"""

from __future__ import annotations

import re

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import EmailValidator
from rest_framework.exceptions import ValidationError

from .constants import KIND_EMAIL, KIND_PHONE

# SMS is delivered to US numbers only (PHONE_REGION_CHOICES), so form phones are US numbers.
FORM_PHONE_REGION = "1-US"
# The longest address a send-verification challenge, a ContactEmail and an EmailAuthChallenge can hold.
MAX_EMAIL_LENGTH = 254
INVALID_EMAIL = "Enter a valid email address."
INVALID_PHONE = "Enter a valid US phone number."
# The formatting authn's contact-phone serializer (``normalize_and_validate_us_phone``) accepts around the digits.
_PHONE_FORMATTING = re.compile(r"[\s()\-.]")
_US_NATIONAL = re.compile(r"[2-9]\d{9}")
# Like the form's answer rules (dynamic_forms services/schema/normalize/contact.py): no bare "localhost" domain, so a
# code is never sent to an address the submission would then refuse.
_validate_email = EmailValidator(allowlist=())


def normalize_dynamic_form_destination(kind: str, value) -> str:
    """The normalized destination of a dynamic form code: a lower-cased email address, or a US number in E.164.

    ``kind`` is ``"email"`` or ``"phone"``. A phone may be typed as 10 national digits or with a ``+1``/``1`` country
    code, with spaces, dots, dashes or parentheses between the digits (the contact-phone rules); any other character
    is refused rather than silently dropped. Raises DRF ``ValidationError({"destination": ...})`` for anything else.
    """
    raw = value.strip() if isinstance(value, str) else ""
    if kind == KIND_EMAIL:
        return _normalize_email(raw)
    if kind != KIND_PHONE:
        raise ValidationError({"destination": "Unsupported destination."})
    return _normalize_phone(raw)


def _normalize_email(raw: str) -> str:
    from apps.authn.services.email.auth_email import normalize_email

    normalized = normalize_email(raw)
    if len(normalized) > MAX_EMAIL_LENGTH:
        raise ValidationError({"destination": INVALID_EMAIL})
    try:
        _validate_email(normalized)
    except DjangoValidationError:
        raise ValidationError({"destination": INVALID_EMAIL}) from None
    return normalized


def _normalize_phone(raw: str) -> str:
    from apps.authn.services.contacts.contact_phones import national_to_e164

    cleaned = _PHONE_FORMATTING.sub("", raw)
    digits = cleaned[1:] if cleaned.startswith("+") else cleaned
    if not (digits.isascii() and digits.isdigit()):
        raise ValidationError({"destination": INVALID_PHONE})
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if not _US_NATIONAL.fullmatch(digits):
        raise ValidationError({"destination": INVALID_PHONE})
    return national_to_e164(digits, FORM_PHONE_REGION)
