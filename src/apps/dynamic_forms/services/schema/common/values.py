"""Strict parsers shared by config validation and answer normalization (no database access)."""

import math
import re
from datetime import date, datetime, time
from decimal import Decimal

from .errors import InvalidValue

DATE_FORMAT = "%Y-%m-%d"
TIME_FORMAT = "%H:%M"
DATETIME_FORMAT = "%Y-%m-%dT%H:%M"
NUMBER_LIMIT = Decimal("1000000000000000")  # 1e15: beyond this, floats lose whole-number precision.

# ASCII digits only (``\d`` alone also matches other scripts' digits); always used with fullmatch().
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)
_TIME = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d", re.ASCII)
_DATETIME = re.compile(r"\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d", re.ASCII)
_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d{1,3})?", re.ASCII)
_PHONE_FORMATTING = re.compile(r"[\s()\-.]")


def is_int(value) -> bool:
    """True for real integers (``bool`` is not a number here)."""
    return isinstance(value, int) and not isinstance(value, bool)


def parse_date(value) -> date:
    if not isinstance(value, str) or not _DATE.fullmatch(value.strip()):
        raise InvalidValue("Enter a valid date (YYYY-MM-DD).")
    try:
        return datetime.strptime(value.strip(), DATE_FORMAT).date()
    except ValueError:
        raise InvalidValue("Enter a valid date (YYYY-MM-DD).") from None


def parse_time(value) -> time:
    if not isinstance(value, str) or not _TIME.fullmatch(value.strip()):
        raise InvalidValue("Enter a valid time (HH:MM, 24-hour).")
    return datetime.strptime(value.strip(), TIME_FORMAT).time()


def parse_datetime(value) -> datetime:
    """A naive local date and time ("YYYY-MM-DDTHH:MM", site timezone)."""
    if not isinstance(value, str) or not _DATETIME.fullmatch(value.strip()):
        raise InvalidValue("Enter a valid date and time (YYYY-MM-DDTHH:MM).")
    try:
        return datetime.strptime(value.strip(), DATETIME_FORMAT)
    except ValueError:
        raise InvalidValue("Enter a valid date and time (YYYY-MM-DDTHH:MM).") from None


def iso_date(value: date) -> str:
    return value.isoformat()


def iso_time(value: time) -> str:
    return value.isoformat(timespec="minutes")


def iso_datetime(value: datetime) -> str:
    return value.isoformat(timespec="minutes")


def parse_number(value) -> Decimal:
    """A finite number from a JSON number or a plain decimal string; booleans, NaN and infinity are refused."""
    if isinstance(value, bool) or value is None:
        raise InvalidValue("Enter a number.")
    if isinstance(value, float):
        if not math.isfinite(value):
            raise InvalidValue("Enter a number.")
        number = Decimal(repr(value))
    elif isinstance(value, int):
        number = Decimal(value)
    elif isinstance(value, str) and _NUMBER.fullmatch(value.strip()):
        number = Decimal(value.strip())  # the pattern only admits plain decimals
    else:
        raise InvalidValue("Enter a number.")
    if abs(number) > NUMBER_LIMIT:
        raise InvalidValue("Enter a number between -1,000,000,000,000,000 and 1,000,000,000,000,000.")
    return number


def number_to_json(number: Decimal) -> int | float:
    """Whole numbers become ``int``; everything else a ``float``."""
    if number == number.to_integral_value():
        return int(number)
    return float(number)


def decimal_places(number: Decimal) -> int:
    exponent = number.normalize().as_tuple().exponent
    return max(0, -exponent) if isinstance(exponent, int) else 0


def format_number(value) -> str:
    """Human text for a stored number without scientific notation ("0.00001", "12")."""
    if is_int(value):
        return str(value)
    text = format(Decimal(repr(value)), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def normalize_us_phone(value) -> str:
    """Ten US national digits from "(209) 555-0100", "209.555.0100", "+1 209 555 0100" or "12095550100".

    Same result as authn's ``normalize_dynamic_form_destination("phone", ...)`` (region 1-US, national number
    ``[2-9]XXXXXXXXX``) so form answers and form verification codes agree on the number; re-implemented here because
    the authn helpers live next to database code.
    """
    if not isinstance(value, str):
        raise InvalidValue("Enter a phone number.")
    cleaned = _PHONE_FORMATTING.sub("", value.strip())
    digits = cleaned[1:] if cleaned.startswith("+") else cleaned
    if not digits.isascii() or not digits.isdigit():
        raise InvalidValue("Enter a US phone number using digits only.")
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10:
        raise InvalidValue("Enter a 10-digit US phone number.")
    if digits[0] in "01":
        raise InvalidValue("Enter a valid US phone number (the area code cannot start with 0 or 1).")
    return digits


def format_us_phone(digits: str) -> str:
    """Format ten national digits as "(209) 555-0100"; anything else is returned unchanged."""
    if isinstance(digits, str) and len(digits) == 10 and digits.isdigit():
        return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
    return str(digits or "")


def us_phone_e164(digits: str) -> str:
    return f"+1{digits}"
