"""Date, time and date-time answers. Date-times are naive local times in the site timezone."""

from ..common.errors import InvalidValue
from ..common.values import iso_date, iso_datetime, iso_time, parse_date, parse_datetime, parse_time


def _human_datetime(value: str) -> str:
    return value.replace("T", " ")


def _check_bounds(parsed, config: dict, parser, keys: tuple[str, str], noun: str, show=str) -> None:
    low_key, high_key = keys
    low = parser(config[low_key]) if config.get(low_key) else None
    high = parser(config[high_key]) if config.get(high_key) else None
    if low is not None and parsed < low:
        raise InvalidValue(f"Choose a {noun} on or after {show(config[low_key])}.")
    if high is not None and parsed > high:
        raise InvalidValue(f"Choose a {noun} on or before {show(config[high_key])}.")


def normalize_date(raw, config: dict) -> str:
    parsed = parse_date(raw)
    _check_bounds(parsed, config, parse_date, ("min_date", "max_date"), "date")
    return iso_date(parsed)


def normalize_time(raw, config: dict) -> str:
    parsed = parse_time(raw)
    _check_bounds(parsed, config, parse_time, ("min_time", "max_time"), "time")
    return iso_time(parsed)


def normalize_datetime(raw, config: dict) -> str:
    parsed = parse_datetime(raw)
    _check_bounds(
        parsed, config, parse_datetime, ("min_datetime", "max_datetime"), "date and time", show=_human_datetime
    )
    return iso_datetime(parsed)
