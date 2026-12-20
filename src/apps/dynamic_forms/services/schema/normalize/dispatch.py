"""normalize_answer(): type validation of one respondent answer (no database access).

Empty input (None, blank string, empty list/dict, an unticked consent box) returns ``None``; the submission layer
decides whether an empty answer is allowed (``required``). Verification of email/phone values, upload ownership and
member_profile resolution are also the submission layer's job.
"""

from dataclasses import dataclass
from typing import Any

from ..common.errors import AnswerError, InvalidValue
from ..registry.catalog import get_field_type
from .choice import (
    normalize_checkboxes,
    normalize_consent,
    normalize_linear_scale,
    normalize_number,
    normalize_rating,
    normalize_single_choice,
    normalize_yes_no,
)
from .contact import normalize_email, normalize_phone, normalize_url
from .files import normalize_file_upload
from .temporal import normalize_date, normalize_datetime, normalize_time
from .text import normalize_full_name, normalize_line, normalize_paragraph, normalize_short_text

REQUIRED_MESSAGE = "This question is required."
NO_ANSWER_MESSAGE = "This item does not take an answer."
UNSUPPORTED_MESSAGE = "This question cannot be answered."

# Each normalizer receives a non-empty raw value and the item's resolved config; it returns the canonical value
# (or None for "no answer", e.g. an all-blank full name or an unticked consent box) or raises InvalidValue.
NORMALIZERS = {
    "short_text": normalize_short_text,
    "paragraph": normalize_paragraph,
    "full_name": normalize_full_name,
    "first_name": normalize_line,
    "middle_name": normalize_line,
    "last_name": normalize_line,
    "organization": normalize_line,
    "job_title": normalize_line,
    "email": normalize_email,
    "phone": normalize_phone,
    "url": normalize_url,
    "number": normalize_number,
    "single_choice": normalize_single_choice,
    "dropdown": normalize_single_choice,
    "checkboxes": normalize_checkboxes,
    "yes_no": normalize_yes_no,
    "rating": normalize_rating,
    "linear_scale": normalize_linear_scale,
    "date": normalize_date,
    "time": normalize_time,
    "datetime": normalize_datetime,
    "file_upload": normalize_file_upload,
    "consent": normalize_consent,
}


@dataclass(frozen=True)
class NormalizedAnswer:
    """A valid, canonical answer value (JSON-serializable): str, int, float, bool, list or dict."""

    value: Any


def is_empty(raw) -> bool:
    """None, a blank string, or an empty list/dict."""
    if raw is None:
        return True
    if isinstance(raw, str):
        return not raw.strip()
    if isinstance(raw, list | dict):
        return not raw
    return False


def normalize_answer(item: dict, raw) -> NormalizedAnswer | None:
    """Validate ``raw`` against ``item`` (a normalized schema item). Raises AnswerError with English messages.

    When the item has a custom ``error_message`` it replaces the built-in message of any validation failure.
    """
    field_type = get_field_type(item.get("type"))
    if field_type is None:
        raise AnswerError(UNSUPPORTED_MESSAGE)
    if not field_type.has_answer:
        if is_empty(raw):
            return None
        raise AnswerError(NO_ANSWER_MESSAGE)
    if is_empty(raw):
        return None
    config = field_type.resolve_config(item.get("config") if isinstance(item.get("config"), dict) else None)
    try:
        value = NORMALIZERS[field_type.type](raw, config)
    except InvalidValue as exc:
        custom = item.get("error_message")
        raise AnswerError(custom if isinstance(custom, str) and custom.strip() else exc.message) from None
    return None if value is None else NormalizedAnswer(value)
