"""Answer snapshot entries: the exact submitted value plus the wording needed to read it later (DESIGN 3.6).

Never put codes, tokens, challenge ids or contact ids into a snapshot: only the whitelisted extras below are kept.
"""

import copy

from apps.dynamic_forms.services.schema import NormalizedAnswer, get_field_type, resolved_config
from apps.dynamic_forms.services.schema.registry.base import SOURCES

from .display import compute_display

VERIFICATION_KINDS = ("account_contact", "form_code", "none")
VERIFIABLE_TYPES = frozenset({"email", "phone"})
OPTION_TYPES = frozenset({"single_choice", "dropdown", "checkboxes"})
_LIST_TYPES = frozenset({"checkboxes", "file_upload"})
_NUMBER_TYPES = frozenset({"number", "rating", "linear_scale"})
_BOOL_TYPES = frozenset({"yes_no", "consent"})
_NAME_PARTS = frozenset({"first", "middle", "last"})
_EXTRA_KEYS = frozenset({"verified", "verification", "files", "source"})
_FILE_FIELDS = {"upload_id": str, "name": str, "size": int, "content_type": str}


def option_labels(item: dict, value) -> list[str]:
    """Labels of the selected option ids, in the stored order (unknown ids fall back to the id)."""
    labels = {option.get("id"): option.get("label") for option in resolved_config(item).get("options") or []}
    selected = value if isinstance(value, list) else [value]
    return [labels.get(option_id) or str(option_id) for option_id in selected]


def _is_normalized(type_: str, value) -> bool:
    if type_ == "full_name":
        return isinstance(value, dict) and set(value) <= _NAME_PARTS and all(isinstance(v, str) for v in value.values())
    if type_ in _LIST_TYPES:
        return isinstance(value, list) and all(isinstance(v, str) for v in value)
    if type_ in _NUMBER_TYPES:
        return isinstance(value, int | float) and not isinstance(value, bool)
    if type_ in _BOOL_TYPES:
        return isinstance(value, bool)
    return isinstance(value, str)


def _check_value(type_, value) -> None:
    """Only normalized answers are stored: never a raw answer object carrying codes, tokens or contact ids."""
    field_type = get_field_type(type_)
    if value is None or field_type is None:
        return
    if not field_type.has_answer or not _is_normalized(type_, value):
        raise ValueError(f"A {type_} snapshot needs a normalized answer value, not {type(value).__name__}.")


def _clean_file(file: dict) -> dict:
    cleaned = {}
    for key, kind in _FILE_FIELDS.items():
        value = file.get(key)
        cleaned[key] = kind(value) if value is not None else (0 if kind is int else "")
    return cleaned


def _verification(value, extra: dict) -> dict:
    kind = extra.get("verification") or "none"
    if kind not in VERIFICATION_KINDS:
        raise ValueError(f"Unknown verification kind: {kind!r}")
    verified = bool(extra.get("verified")) and value is not None
    if verified and kind == "none":
        raise ValueError("A verified answer needs its verification kind (account_contact or form_code).")
    return {"verified": verified, "verification": kind if verified else "none"}


def snapshot_answer(item: dict, value, **extra) -> dict:
    """One snapshot entry for ``item`` (a normalized schema item) and its normalized ``value`` (None = unanswered).

    Extras: ``verified`` + ``verification`` ("account_contact" | "form_code") for email/phone,
    ``files`` (``[{"upload_id", "name", "size", "content_type"}]``) for file uploads, ``source`` to override
    the item's source.
    """
    unknown = set(extra) - _EXTRA_KEYS
    if unknown:
        raise TypeError(f"Unexpected snapshot fields: {', '.join(sorted(unknown))}")
    if isinstance(value, NormalizedAnswer):
        value = value.value
    type_ = item.get("type")
    _check_value(type_, value)
    source = extra.get("source") or item.get("source") or "user_input"
    if source not in SOURCES:
        raise ValueError(f"Unknown answer source: {str(source)[:40]!r}")
    entry = {
        "id": item["id"],
        "type": type_,
        "label": item.get("label") or "",
        "source": source,
        "value": copy.deepcopy(value),
    }
    if type_ in OPTION_TYPES:
        entry["labels"] = option_labels(item, value) if value is not None else []
    if type_ in VERIFIABLE_TYPES:
        entry.update(_verification(value, extra))
    if type_ == "file_upload":
        files = extra.get("files") if value is not None else None
        entry["files"] = [_clean_file(file) for file in files or [] if isinstance(file, dict)]
    entry["display"] = compute_display(entry, item)
    return entry
