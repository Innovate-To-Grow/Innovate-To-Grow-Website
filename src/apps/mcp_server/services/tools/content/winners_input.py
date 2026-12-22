"""``update_winners_display``'s arguments as the Winners display page's POST: the saved settings, with what the call
gives in their place, so the page's own form (``WinnersDisplayForm``) validates exactly what a Save there would."""

import re

from apps.event.admin.schedule.winners_form import BLOCK_FIELDS, BLOCK_PREFIX, LABEL_FIELD_PREFIX, SIZE_FIELD_PREFIX
from apps.event.services.schedule_display import (
    AWARD_LABEL_MAX_LENGTH,
    CUSTOM_HTML_DEFAULT_POSITION,
    CUSTOM_HTML_MAX_BLOCKS,
    CUSTOM_HTML_MAX_LENGTH,
    CUSTOM_HTML_POSITION_LABELS,
    GRAND_STYLE_LABELS,
    HEADING_MAX_LENGTH,
    TEXT_SIZE_LABELS,
    TEXT_SIZE_TARGETS,
    normalize_winners_display,
)

from ..core import ToolError

# The page's grouped settings: argument key -> form field.
GROUPS = {"grand": {"show": "grand_show", "style": "grand_style"}, "tracks": {"show": "tracks_show"}}
_ARGUMENT_OF = {field: f"{group}.{key}" for group, keys in GROUPS.items() for key, field in keys.items()}
_BLOCK_FIELD = re.compile(rf"{BLOCK_PREFIX}-(\d+)-(\w+)")
NEW_BLOCK = {"id": "", "position": CUSTOM_HTML_DEFAULT_POSITION, "enabled": True, "html": ""}
SETTINGS = ("show_winners", "heading", "show_event_name", *GROUPS, "award_labels", "sizes", "custom_html")

CHOICES = {
    "grand_style": GRAND_STYLE_LABELS,
    "text_size": TEXT_SIZE_LABELS,
    "size_targets": {target: f"{label}: {hint}" for target, (label, hint) in TEXT_SIZE_TARGETS.items()},
    "custom_html_position": CUSTOM_HTML_POSITION_LABELS,
    "custom_html_max_blocks": CUSTOM_HTML_MAX_BLOCKS,
    "custom_html_max_length": CUSTOM_HTML_MAX_LENGTH,
    "heading_max_length": HEADING_MAX_LENGTH,
    "award_label_max_length": AWARD_LABEL_MAX_LENGTH,
}

SCHEDULE_ID = {"type": "string", "format": "uuid", "description": "The schedule; get_winners_display gives it."}
_FLAG = {"type": "boolean"}
_BLOCK = {
    "type": "object",
    "properties": {
        "id": {"type": "string", "description": "A saved block's id, to change that block; leave out for a new one."},
        "position": {"type": "string", "enum": list(CUSTOM_HTML_POSITION_LABELS)},
        "enabled": _FLAG,
        "html": {"type": "string", "maxLength": CUSTOM_HTML_MAX_LENGTH},
    },
    "additionalProperties": False,
}
UPDATE_SCHEMA = {
    "properties": {
        "schedule_id": SCHEDULE_ID,
        "show_winners": {**_FLAG, "description": "The reveal. Turning it on or off needs an Admin's approval."},
        "heading": {"type": "string", "maxLength": HEADING_MAX_LENGTH, "description": "Blank for “Winners!”."},
        "show_event_name": _FLAG,
        "grand": {
            "type": "object",
            "properties": {"show": _FLAG, "style": {"type": "string", "enum": list(GRAND_STYLE_LABELS)}},
            "additionalProperties": False,
        },
        "tracks": {"type": "object", "properties": {"show": _FLAG}, "additionalProperties": False},
        "award_labels": {
            "type": "object",
            "additionalProperties": {"type": "string", "maxLength": AWARD_LABEL_MAX_LENGTH},
            "description": "Class code -> label; blank for the sheet's label or the default.",
        },
        "sizes": {
            "type": "object",
            "properties": {target: {"type": "string", "enum": list(TEXT_SIZE_LABELS)} for target in TEXT_SIZE_TARGETS},
            "additionalProperties": False,
        },
        "custom_html": {"type": "array", "maxItems": CUSTOM_HTML_MAX_BLOCKS, "items": _BLOCK},
    },
    "required": ["schedule_id"],
}


def form_data(form, schedule, arguments: dict) -> dict:
    """The POST a Save on the page would send for this change (``form``: the page's unbound form for ``schedule``)."""
    _known(arguments, "update_winners_display", ("schedule_id", *SETTINGS))
    saved = normalize_winners_display(schedule.winners_display)
    data = form.initial_values(schedule.show_winners, saved)
    for name in ("show_winners", "show_event_name"):
        if name in arguments:
            data[name] = _flag(arguments[name], name)
    if "heading" in arguments:
        data["heading"] = _text(arguments["heading"], "heading")
    for group in ("grand", "tracks"):  # GROUPS' keys, named here so each argument read is spelled out
        fields = GROUPS[group]
        for key, value in _known(arguments.get(group), group, fields).items():
            data[fields[key]] = _flag(value, f"{group}.{key}") if key == "show" else _text(value, f"{group}.{key}")
    for code, label in _known(arguments.get("award_labels"), "award_labels", form.label_codes).items():
        data[LABEL_FIELD_PREFIX + code] = _text(label, f"award_labels.{code}")
    for target, size in _known(arguments.get("sizes"), "sizes", TEXT_SIZE_TARGETS).items():
        data[SIZE_FIELD_PREFIX + target] = _text(size, f"sizes.{target}")
    if "custom_html" in arguments:
        data = {key: value for key, value in data.items() if not _BLOCK_FIELD.fullmatch(key)}
        data |= _blocks(arguments["custom_html"], saved["custom_html"])
    return data


def _blocks(value, saved: list[dict]) -> dict:
    """The blocks as the page's fields, in the order given. A block with a saved block's id keeps what it leaves out."""
    if not isinstance(value, list):
        raise ToolError("'custom_html' must be the list of blocks, in order (an empty list removes them all).")
    if len(value) > CUSTOM_HTML_MAX_BLOCKS:
        raise ToolError(f"The section takes at most {CUSTOM_HTML_MAX_BLOCKS} custom HTML blocks.")
    by_id = {block["id"]: block for block in saved}
    data = {}
    for index, item in enumerate(value):
        where = f"custom_html[{index}]"
        given = _known(item, where, BLOCK_FIELDS)
        block = {**by_id.get(_text(given.get("id"), f"{where}.id"), NEW_BLOCK), **given}
        for name in BLOCK_FIELDS:
            check = _flag if name == "enabled" else _text
            data[f"{BLOCK_PREFIX}-{index}-{name}"] = check(block[name], f"{where}.{name}")
    return data


def form_errors(form) -> str:
    """The form's errors, each under the argument it came from, e.g. "grand.style: Select a valid choice. …"."""
    return "; ".join(
        (f"{_argument(name)}: " if name != "__all__" else "") + " ".join(messages)
        for name, messages in form.field_errors().items()
    )


def _argument(field: str) -> str:
    if match := _BLOCK_FIELD.fullmatch(field):
        return f"custom_html[{match[1]}].{match[2]}"
    for prefix, group in ((LABEL_FIELD_PREFIX, "award_labels"), (SIZE_FIELD_PREFIX, "sizes")):
        if field.startswith(prefix):
            return f"{group}.{field.removeprefix(prefix)}"
    return _ARGUMENT_OF.get(field, field)


def _known(value, where: str, allowed) -> dict:
    """``value`` as an object with no keys but ``allowed`` (``None``: nothing given)."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ToolError(f"'{where}' must be an object.")
    unknown = sorted(set(value) - set(allowed), key=str)
    if unknown:
        offered = ", ".join(allowed) or "nothing here"
        raise ToolError(f"Nothing was saved: {where} takes no {', '.join(map(repr, unknown))} (it takes {offered}).")
    return value


def _flag(value, where: str) -> bool:
    if not isinstance(value, bool):
        raise ToolError(f"'{where}' must be true or false.")
    return value


def _text(value, where: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ToolError(f"'{where}' must be a string.")
    return value
