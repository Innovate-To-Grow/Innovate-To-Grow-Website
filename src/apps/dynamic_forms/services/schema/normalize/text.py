"""Text answers: short answer, paragraph, single-line identity fields and the structured full name."""

from ..common.errors import InvalidValue
from ..common.plain_text import clean_answer_text

# Member.first_name/last_name hold 150 characters, Member.middle_name 255.
NAME_PART_LIMITS = {"first": 150, "middle": 255, "last": 150}
_NAME_SHAPE_MESSAGE = "Enter the name as separate first, middle and last name parts."

_PATTERNS = {
    "letters": (lambda text: all(ch.isalpha() or ch == " " for ch in text), "Use letters and spaces only."),
    "digits": (lambda text: text.isascii() and text.isdigit(), "Use digits (0-9) only."),
    "alphanumeric": (
        lambda text: all(ch.isalnum() or ch == " " for ch in text),
        "Use letters, digits and spaces only.",
    ),
    "no_spaces": (lambda text: not any(ch.isspace() for ch in text), "Do not use spaces."),
}


def _check_length(text: str, config: dict) -> str:
    min_length, max_length = config.get("min_length"), config.get("max_length")
    if min_length and len(text) < min_length:
        raise InvalidValue(f"Enter at least {min_length} characters.")
    if max_length and len(text) > max_length:
        raise InvalidValue(f"Enter no more than {max_length} characters.")
    return text


def normalize_short_text(raw, config: dict) -> str:
    text = _check_length(clean_answer_text(raw), config)
    rule = _PATTERNS.get(config.get("pattern") or "")
    if rule and not rule[0](text):
        raise InvalidValue(rule[1])
    return text


def normalize_paragraph(raw, config: dict) -> str:
    return _check_length(clean_answer_text(raw, multiline=True), config)


def normalize_line(raw, config: dict) -> str:
    """first_name, middle_name, last_name, organization, job_title."""
    return _check_length(clean_answer_text(raw), config)


def normalize_full_name(raw, config: dict) -> dict | None:
    if not isinstance(raw, dict) or set(raw) - set(NAME_PART_LIMITS):
        raise InvalidValue(_NAME_SHAPE_MESSAGE)
    parts = {}
    for key, limit in NAME_PART_LIMITS.items():
        value = raw.get(key)
        parts[key] = "" if value is None else clean_answer_text(value)
        if len(parts[key]) > limit:
            raise InvalidValue(f"Each part of the name must be at most {limit} characters.")
    show_middle = config.get("show_middle", True)
    if not show_middle:
        parts["middle"] = ""
    if not any(parts.values()):
        return None
    if not parts["first"] or not parts["last"]:
        raise InvalidValue("Enter both a first name and a last name.")
    if show_middle and config.get("require_middle") and not parts["middle"]:
        raise InvalidValue("Enter a middle name.")
    return parts
