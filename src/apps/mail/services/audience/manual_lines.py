"""Reading the Manual Emails field: one address per entry, entries separated by new lines, commas or semicolons."""

import re

from django.core.exceptions import ValidationError
from django.core.validators import validate_email

_SEPARATORS = re.compile(r"[,;\r\n]+")


def split_manual_entries(body: str) -> list[str]:
    """The non-empty, stripped entries of ``body``; a line holding several addresses yields one entry each."""
    return [entry.strip() for entry in _SEPARATORS.split(body or "") if entry.strip()]


def is_single_address(entry: str) -> bool:
    try:
        validate_email(entry)
    except ValidationError:
        return False
    return True


def invalid_manual_entries(body: str) -> list[str]:
    return [entry for entry in split_manual_entries(body) if not is_single_address(entry)]
