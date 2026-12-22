"""Number, choice, yes/no, rating, linear scale and consent answers."""

from decimal import Decimal

from ..common.errors import InvalidValue
from ..common.values import decimal_places, format_number, is_int, number_to_json, parse_number


def normalize_number(raw, config: dict) -> int | float:
    number = parse_number(raw)
    if config.get("integer_only") and number != number.to_integral_value():
        raise InvalidValue("Enter a whole number.")
    places = config.get("decimal_places")
    if places is not None and decimal_places(number) > places:
        raise InvalidValue("Enter a whole number." if places == 0 else f"Use at most {places} decimal places.")
    low, high = config.get("min"), config.get("max")
    if low is not None and number < Decimal(repr(low)):
        raise InvalidValue(f"Enter a number greater than or equal to {format_number(low)}.")
    if high is not None and number > Decimal(repr(high)):
        raise InvalidValue(f"Enter a number less than or equal to {format_number(high)}.")
    return number_to_json(number)


def option_ids(config: dict) -> list[str]:
    return [option["id"] for option in config.get("options") or []]


def normalize_single_choice(raw, config: dict) -> str | None:
    """single_choice and dropdown: one option id."""
    if not isinstance(raw, str) or raw not in option_ids(config):
        raise InvalidValue("Select one of the available options.")
    return raw


def normalize_checkboxes(raw, config: dict) -> list[str] | None:
    if not isinstance(raw, list) or not all(isinstance(value, str) for value in raw):
        raise InvalidValue("Select options from the list.")
    if len(set(raw)) != len(raw):
        raise InvalidValue("Each option can be selected only once.")
    ids = option_ids(config)
    if any(value not in ids for value in raw):
        raise InvalidValue("Select options from the list.")
    low, high = config.get("min_selections"), config.get("max_selections")
    if low and len(raw) < low:
        raise InvalidValue(f"Select at least {low} options.")  # an empty list never gets here, so low >= 2
    if high and len(raw) > high:
        raise InvalidValue(f"Select no more than {high} options." if high > 1 else "Select only 1 option.")
    selected = set(raw)
    return [option_id for option_id in ids if option_id in selected]  # stable option order


def normalize_yes_no(raw, config: dict) -> bool:
    if not isinstance(raw, bool):
        raise InvalidValue("Choose yes or no.")
    return raw


def _whole(raw) -> int:
    if is_int(raw):
        return raw
    if isinstance(raw, float) and raw.is_integer():
        return int(raw)
    raise InvalidValue("Choose a value from the scale.")


def normalize_rating(raw, config: dict) -> int:
    high = config.get("max") or 5
    value = _whole(raw)
    if not 1 <= value <= high:
        raise InvalidValue(f"Choose a rating from 1 to {high}.")
    return value


def normalize_linear_scale(raw, config: dict) -> int:
    low = config.get("min", 1)
    high = config.get("max") or 5
    value = _whole(raw)
    if not low <= value <= high:
        raise InvalidValue(f"Choose a value from {low} to {high}.")
    return value


def normalize_consent(raw, config: dict) -> bool | None:
    """Ticked consent is ``True``; an unticked box is no answer (``None``), so "required" means "must agree"."""
    if not isinstance(raw, bool):
        raise InvalidValue("Tick the box to agree.")
    return True if raw else None
