"""validate_items(): the single server-side gate for a form's question list."""

import copy
import re

from ..common.errors import ALL_KEY, AnswerError, ErrorBag, InvalidValue
from ..common.plain_text import check_plain_text
from ..normalize.dispatch import is_empty, normalize_answer
from ..registry.base import ACCESS_MODES, ITEM_ID_PATTERN, MAX_ITEMS, RESERVED_IDS, FieldType
from ..registry.catalog import compatible_type_group, get_field_type
from .config import validate_config
from .item_fields import ITEM_KEYS, clean_layout, clean_question_texts, clean_source, clean_verification

_ITEM_ID = re.compile(ITEM_ID_PATTERN, re.ASCII)  # always fullmatch: "$" alone accepts a trailing newline
_QUESTION_ORDER = (
    "id",
    "type",
    "label",
    "help_text",
    "placeholder",
    "required",
    "default",
    "error_message",
    "config",
    "source",
    "account",
    "verification",
)


def _previous_groups(previous_items) -> dict[str, set[str]]:
    groups: dict[str, set[str]] = {}
    for item in previous_items or []:
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            groups.setdefault(item["id"], set()).add(compatible_type_group(item.get("type")))
    return groups


def _clean_default(item: dict, field_type: FieldType, raw_default, errors: list[str]):
    if is_empty(raw_default) or item["source"] == "member_profile":
        return None  # defaults are ignored for account-linked questions
    if not field_type.supports_default:
        errors.append(f"{field_type.label} questions cannot have a default answer.")
        return None
    try:
        if isinstance(raw_default, str):
            check_plain_text(raw_default)  # a default is admin-authored text, unlike a respondent's answer
        answer = normalize_answer({**item, "error_message": ""}, raw_default)
    except InvalidValue as exc:
        errors.append(f"Default answer: {exc.message}")
        return None
    except AnswerError as exc:
        errors.append(f"Default answer: {' '.join(exc.messages)}")
        return None
    return None if answer is None else answer.value


def _clean_question(raw: dict, field_type: FieldType, access_mode: str, errors: list[str]) -> dict:
    item = {"id": raw["id"], "type": field_type.type, **clean_question_texts(raw, field_type, errors)}
    item["config"], config_errors = validate_config(field_type, raw.get("config"))
    errors.extend(config_errors)
    item["source"], item["account"] = clean_source(raw, field_type, access_mode, errors)
    item["verification"] = clean_verification(raw, field_type, errors)
    if item["source"] == "member_profile":
        item["placeholder"] = ""
    item["default"] = None if config_errors else _clean_default(item, field_type, raw.get("default"), errors)
    return {key: item[key] for key in _QUESTION_ORDER}


def _clean_item(raw, index: int, access_mode: str, seen: set[str], bag: ErrorBag) -> dict | None:
    if not isinstance(raw, dict):
        bag.add(ALL_KEY, f"Item {index + 1} is not a valid question.")
        return None
    item_id = raw.get("id")
    if not isinstance(item_id, str) or not _ITEM_ID.fullmatch(item_id):
        bag.add(ALL_KEY, f"Item {index + 1} has an invalid id (3-40 lowercase letters, digits or underscores).")
        return None
    if item_id in RESERVED_IDS:
        bag.add(ALL_KEY, f'Item {index + 1} uses the reserved id "{item_id}"; choose another id.')
        return None
    if item_id in seen:
        bag.add(item_id, "This id is used by more than one item.")
        return None
    seen.add(item_id)
    field_type = get_field_type(raw.get("type"))
    if field_type is None:
        bag.add(item_id, "Unknown question type.")
        return None
    errors: list[str] = [f'Unknown property "{str(key)[:40]}".' for key in raw if key not in ITEM_KEYS]
    if field_type.is_layout:
        item = clean_layout(raw, field_type, errors)
    else:
        item = _clean_question(raw, field_type, access_mode, errors)
    bag.extend(item_id, errors)
    return item


def _check_reuse(items: list[dict], previous_items, bag: ErrorBag) -> None:
    previous = _previous_groups(previous_items)
    for item in items:
        groups = previous.get(item["id"])
        if groups and groups != {compatible_type_group(item["type"])}:
            bag.add(
                item["id"],
                "This id belonged to a different kind of question in a published version. "
                "Add a new question instead of changing this one's type.",
            )


def validate_items(items, *, access_mode: str, previous_items=None) -> list[dict]:
    """Return normalized items or raise SchemaError keyed by item id (or "__all__").

    ``previous_items`` is the union of the items of every published version: an id seen there may only
    reappear with a type of the same compatible_type_group().
    """
    bag = ErrorBag()
    if access_mode not in ACCESS_MODES:
        bag.add(ALL_KEY, "Unknown access mode.")
    if not isinstance(items, list):
        bag.add(ALL_KEY, "The questions must be a list.")
        bag.raise_if_any()
    if len(items) > MAX_ITEMS:
        bag.add(ALL_KEY, f"A form can have at most {MAX_ITEMS} items.")
        bag.raise_if_any()
    seen: set[str] = set()
    cleaned = [_clean_item(raw, index, access_mode, seen, bag) for index, raw in enumerate(items)]
    normalized = [item for item in cleaned if item is not None]
    _check_reuse(normalized, previous_items, bag)
    bag.raise_if_any()
    return normalized


def public_items(items) -> list[dict]:
    """The item list served to respondents (the SPA). The single place to filter private item data;
    today every stored key is public, so this is a deep copy of the normalized items."""
    return [copy.deepcopy(item) for item in items or [] if isinstance(item, dict) and get_field_type(item.get("type"))]
