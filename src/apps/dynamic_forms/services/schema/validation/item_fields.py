"""Normalization of the fields every item carries: texts, requiredness, answer source, account link, verification."""

from ..common.errors import InvalidValue
from ..common.plain_text import clean_text
from ..registry.base import (
    ACCOUNT_ACCESS_MODES,
    ERROR_MESSAGE_MAX,
    HELP_TEXT_MAX,
    LABEL_MAX,
    PLACEHOLDER_MAX,
    SOURCES,
    TEXT_MAX,
    VERIFICATION_MODES,
    FieldType,
)
from ..registry.catalog import PROFILE_FIELD_LABELS, PROFILE_FIELD_MAP

QUESTION_KEYS = frozenset(
    {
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
    }
)
LAYOUT_KEYS = frozenset({"id", "type", "label", "text"})
ITEM_KEYS = QUESTION_KEYS | LAYOUT_KEYS
ACCOUNT_LINK_MESSAGE = "Account-linked fields need Login Required or Restricted access."
_ACCOUNT_KEYS = frozenset({"profile_field", "allow_inline_edit"})
_VERIFICATION_KEYS = frozenset({"mode", "accept_account_verified"})


def _text(raw: dict, key: str, errors: list[str], *, max_length: int, label: str, multiline: bool = False) -> str:
    try:
        return clean_text(raw.get(key), max_length=max_length, multiline=multiline, label=label)
    except InvalidValue as exc:
        errors.append(exc.message if exc.message.startswith(label) else f"{label}: {exc.message}")
        return ""


def _bool(value, default: bool, errors: list[str], label: str) -> bool:
    if value is None:
        return default
    if not isinstance(value, bool):
        errors.append(f"{label} must be true or false.")
        return default
    return value


def _object(value, keys: frozenset, errors: list[str], label: str) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        errors.append(f"{label} settings must be an object.")
        return {}
    unknown = sorted(str(key) for key in value if key not in keys)
    if unknown:
        errors.append(f'Unknown {label.lower()} setting "{unknown[0][:40]}".')
    return value


def clean_layout(raw: dict, field_type: FieldType, errors: list[str]) -> dict:
    """``{"id", "type", "label", "text"}``; texts the type does not use are dropped."""
    item = {"id": raw["id"], "type": field_type.type, "label": "", "text": ""}
    error_count = len(errors)
    if "label" in field_type.layout_fields:
        item["label"] = _text(raw, "label", errors, max_length=LABEL_MAX, label="Title")
    if "text" in field_type.layout_fields:
        item["text"] = _text(raw, "text", errors, max_length=TEXT_MAX, label="Text", multiline=True)
    if len(errors) > error_count:
        return item
    if "label" in field_type.required_layout_fields and not item["label"]:
        errors.append("Add a title.")
    if "text" in field_type.required_layout_fields and not item["text"]:
        errors.append("Add some text.")
    return item


def clean_question_texts(raw: dict, field_type: FieldType, errors: list[str]) -> dict:
    error_count = len(errors)
    label = _text(raw, "label", errors, max_length=LABEL_MAX, label="Question")
    if not label and len(errors) == error_count:
        errors.append("Add the question text.")
    placeholder = _text(raw, "placeholder", errors, max_length=PLACEHOLDER_MAX, label="Placeholder")
    return {
        "label": label,
        "help_text": _text(raw, "help_text", errors, max_length=HELP_TEXT_MAX, label="Help text", multiline=True),
        "placeholder": placeholder if field_type.supports_placeholder else "",
        "required": _bool(raw.get("required"), False, errors, "Required"),
        "error_message": _text(raw, "error_message", errors, max_length=ERROR_MESSAGE_MAX, label="Error message"),
    }


def clean_source(raw: dict, field_type: FieldType, access_mode: str, errors: list[str]) -> tuple[str, dict]:
    """``(source, account)``. member_profile only on the registry's type/profile pairs and on signed-in forms."""
    source = raw.get("source") or "user_input"
    if source not in SOURCES:
        errors.append("Choose whether the answer is entered by the respondent or filled from the account.")
        source = "user_input"
    account = _object(raw.get("account"), _ACCOUNT_KEYS, errors, "Account")
    allow_inline_edit = _bool(account.get("allow_inline_edit"), True, errors, "Allow inline edit")
    if source == "user_input":
        return source, {"profile_field": None, "allow_inline_edit": allow_inline_edit}
    expected = PROFILE_FIELD_MAP.get(field_type.type)
    if expected is None:
        errors.append(f"{field_type.label} questions cannot be filled from the account.")
        return "user_input", {"profile_field": None, "allow_inline_edit": allow_inline_edit}
    if access_mode not in ACCOUNT_ACCESS_MODES:
        errors.append(ACCOUNT_LINK_MESSAGE)
    profile_field = account.get("profile_field") or expected
    if profile_field != expected:
        errors.append(f"This question can only be linked to the account's {PROFILE_FIELD_LABELS[expected].lower()}.")
    return source, {"profile_field": expected, "allow_inline_edit": allow_inline_edit}


def clean_verification(raw: dict, field_type: FieldType, errors: list[str]) -> dict:
    verification = _object(raw.get("verification"), _VERIFICATION_KEYS, errors, "Verification")
    mode = verification.get("mode") or "none"
    if mode not in VERIFICATION_MODES:
        errors.append('Verification must be "none" or "required".')
        mode = "none"
    if mode != "none" and not field_type.supports_verification:
        errors.append("Verification is only available for email and phone questions.")
        mode = "none"
    accept = _bool(verification.get("accept_account_verified"), True, errors, "Accept verified account contacts")
    return {"mode": mode, "accept_account_verified": accept}
