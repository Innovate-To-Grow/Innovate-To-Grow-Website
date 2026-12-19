"""Type-specific ``config`` validation driven by the registry's ConfigKey specs."""

import re

from ..common.errors import InvalidValue
from ..common.plain_text import clean_link, clean_text
from ..common.values import (
    is_int,
    iso_date,
    iso_datetime,
    iso_time,
    number_to_json,
    parse_date,
    parse_datetime,
    parse_number,
    parse_time,
)
from ..registry.base import ConfigKey, FieldType
from ..registry.other_types import FILE_TYPE_CHOICES
from .options import clean_domains, clean_options

_FILE_TYPES = tuple(value for value, _label in FILE_TYPE_CHOICES)
_FILE_TYPE_ALIASES = {"jpg": "jpeg"}
_INT_TEXT = re.compile(r"[+-]?\d{1,7}", re.ASCII)  # DOM inputs post digit strings; ints here stay small


def _range_message(spec: ConfigKey, noun: str) -> str:
    return f"{spec.label} must be {noun} between {spec.min} and {spec.max}."


def _clean_int(value, spec: ConfigKey) -> int:
    if isinstance(value, str) and _INT_TEXT.fullmatch(value.strip()):
        value = int(value.strip())
    elif isinstance(value, float) and value.is_integer():
        value = int(value)
    if not is_int(value) or not spec.min <= value <= spec.max:
        raise InvalidValue(_range_message(spec, "a whole number"))
    return value


def _clean_number(value, spec: ConfigKey) -> int | float:
    try:
        number = parse_number(value)
    except InvalidValue:
        raise InvalidValue(_range_message(spec, "a number")) from None
    if not spec.min <= number <= spec.max:
        raise InvalidValue(_range_message(spec, "a number"))
    return number_to_json(number)


def _clean_bool(value, spec: ConfigKey) -> bool:
    if not isinstance(value, bool):
        raise InvalidValue(f"{spec.label} must be true or false.")
    return value


def _clean_select(value, spec: ConfigKey):
    for choice, _label in spec.choices:
        if value == choice and type(value) is type(choice):
            return choice
        if isinstance(value, str) and is_int(choice) and value.strip() == str(choice):
            return choice
    raise InvalidValue("Choose one of the listed values.")


def _clean_text(value, spec: ConfigKey) -> str:
    max_length = spec.max_length or 2000
    if spec.format == "link":
        return clean_link(value, max_length=max_length, label=spec.label)
    return clean_text(value, max_length=max_length, multiline=spec.kind == "textarea", label=spec.label)


def _clean_file_types(value, spec: ConfigKey) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise InvalidValue(f"{spec.label} must be a list of file types.")
    chosen = {
        _FILE_TYPE_ALIASES.get(name, name) for name in (item.strip().lower().lstrip(".") for item in value) if name
    }
    unknown = sorted(chosen - set(_FILE_TYPES))
    if unknown:
        raise InvalidValue(f"Unsupported file type: {unknown[0][:20]}. Choose from {', '.join(_FILE_TYPES)}.")
    if not chosen:
        raise InvalidValue("Allow at least one file type.")
    return [file_type for file_type in _FILE_TYPES if file_type in chosen]


def _temporal(parser, formatter):
    def clean(value, spec: ConfigKey) -> str:
        return formatter(parser(value))

    return clean


_CLEANERS = {
    "int": _clean_int,
    "number": _clean_number,
    "bool": _clean_bool,
    "select": _clean_select,
    "text": _clean_text,
    "textarea": _clean_text,
    "options": clean_options,
    "domains": clean_domains,
    "filetypes": _clean_file_types,
    "date": _temporal(parse_date, iso_date),
    "time": _temporal(parse_time, iso_time),
    "datetime": _temporal(parse_datetime, iso_datetime),
}


def _is_blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _clean_key(spec: ConfigKey, value, errors: list[str]):
    if spec.kind == "options" and value is None:
        value = []
    if _is_blank(value) and spec.kind not in ("text", "textarea"):
        if spec.required:  # e.g. "options": "" must not slip through as an empty option list
            errors.append(f"{spec.label} is required.")
        return spec.default_value()
    try:
        cleaned = _CLEANERS[spec.kind](value, spec)
    except InvalidValue as exc:
        message = exc.message
        errors.append(message if message.startswith(spec.label) else f"{spec.label}: {message}")
        return spec.default_value()
    if spec.required and not cleaned:
        errors.append(f"{spec.label} is required.")
    return cleaned


def validate_config(field_type: FieldType, raw) -> tuple[dict, list[str]]:
    """Normalize ``raw`` (dict or None) into a complete config: every spec key present, defaults filled in.

    Returns ``(config, errors)``; unknown keys, out-of-range values and failed cross-field checks are errors.
    """
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        return field_type.config_defaults(), ["Field settings must be an object."]
    errors: list[str] = []
    known = {spec.key for spec in field_type.config_spec}
    for key in sorted(str(key) for key in raw if key not in known):
        errors.append(f'Unknown setting "{key[:40]}" for {field_type.label.lower()} questions.')
    config = {spec.key: _clean_key(spec, raw.get(spec.key), errors) for spec in field_type.config_spec}
    if not errors:
        for check in field_type.checks:
            errors.extend(check(config))
    return config, errors
