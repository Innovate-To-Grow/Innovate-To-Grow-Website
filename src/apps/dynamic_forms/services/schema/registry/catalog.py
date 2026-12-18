"""The assembled field registry and lookups derived from it."""

from types import MappingProxyType

from .base import FieldType
from .choice_types import CHOICE_TYPES
from .other_types import OTHER_TYPES
from .text_types import TEXT_TYPES

FIELD_TYPES: dict[str, FieldType] = {
    field_type.type: field_type for field_type in (*TEXT_TYPES, *CHOICE_TYPES, *OTHER_TYPES)
}

QUESTION_TYPES = frozenset(type_ for type_, field_type in FIELD_TYPES.items() if field_type.has_answer)
LAYOUT_TYPES = frozenset(type_ for type_, field_type in FIELD_TYPES.items() if not field_type.has_answer)
CHOICE_OPTION_TYPES = frozenset({"single_choice", "dropdown", "checkboxes"})

# Question type -> the only account field it may be linked to (``account.profile_field``).
PROFILE_FIELD_MAP = MappingProxyType(
    {type_: field_type.profile_fields[0] for type_, field_type in FIELD_TYPES.items() if field_type.profile_fields}
)

# Profile field -> Member attribute for the plain profile fields. full_name reads first/middle/last;
# email and phone are selected among the member's ContactEmail/ContactPhone rows.
PROFILE_MEMBER_ATTRS = MappingProxyType(
    {
        "first_name": "first_name",
        "middle_name": "middle_name",
        "last_name": "last_name",
        "organization": "organization",
        "job_title": "title",
    }
)

PROFILE_FIELD_LABELS = MappingProxyType(
    {
        "first_name": "First name",
        "middle_name": "Middle name",
        "last_name": "Last name",
        "full_name": "Full name",
        "organization": "Organization",
        "job_title": "Job title",
        "email": "Account email address",
        "phone": "Account phone number",
    }
)


def get_field_type(type_) -> FieldType | None:
    return FIELD_TYPES.get(type_) if isinstance(type_, str) else None


def is_question(item) -> bool:
    """True for items that collect an answer (layout items and unknown types are not questions)."""
    return isinstance(item, dict) and item.get("type") in QUESTION_TYPES


def question_items(items) -> list[dict]:
    return [item for item in items or [] if is_question(item)]


def compatible_type_group(type_: str) -> str:
    """Export-column compatibility group: an item id may only change type within its group.

    text-like types share "text"; single choice, dropdown and checkboxes share "choice"; rating and linear
    scale share "scale"; yes/no and consent share "bool"; email, phone, full name ("name"), number, file
    upload ("file") and each temporal type have their own group; layout types are "layout".
    Unknown (retired) types form a group of their own.
    """
    field_type = get_field_type(type_)
    return field_type.export_group if field_type else f"unknown:{type_}"


def resolved_config(item: dict) -> dict:
    """The item's config completed with the registry defaults."""
    field_type = get_field_type(item.get("type"))
    if field_type is None:
        return dict(item.get("config") or {})
    config = item.get("config")
    return field_type.resolve_config(config if isinstance(config, dict) else None)
