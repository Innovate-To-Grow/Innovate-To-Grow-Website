"""Dynamic form schema: field registry, item/settings validation and answer normalization (no database access).

Public API (DESIGN section 3):
- FIELD_TYPES, FieldType, ConfigKey, PROFILE_FIELD_MAP, PROFILE_MEMBER_ATTRS, compatible_type_group(), builder_metadata()
- validate_items(items, *, access_mode, previous_items=None) / validate_settings(settings, *, items, access_mode)
  raise SchemaError(errors: dict[str, list[str]])
- public_items(items)
- normalize_answer(item, raw) -> NormalizedAnswer | None, raises AnswerError(messages)
"""

from .common.errors import AnswerError, SchemaError
from .common.values import format_us_phone, us_phone_e164
from .normalize import REQUIRED_MESSAGE, NormalizedAnswer, email_domain_allowed, is_empty, normalize_answer
from .registry import (
    FIELD_TYPES,
    LAYOUT_TYPES,
    PROFILE_FIELD_MAP,
    PROFILE_MEMBER_ATTRS,
    QUESTION_TYPES,
    ConfigKey,
    FieldType,
    builder_metadata,
    compatible_type_group,
    get_field_type,
    is_question,
    question_items,
    resolved_config,
)
from .validation import (
    ACCOUNT_LINK_MESSAGE,
    DEFAULT_SETTINGS,
    default_settings,
    public_items,
    validate_items,
    validate_settings,
)

__all__ = [
    "ACCOUNT_LINK_MESSAGE",
    "DEFAULT_SETTINGS",
    "FIELD_TYPES",
    "LAYOUT_TYPES",
    "PROFILE_FIELD_MAP",
    "PROFILE_MEMBER_ATTRS",
    "QUESTION_TYPES",
    "REQUIRED_MESSAGE",
    "AnswerError",
    "ConfigKey",
    "FieldType",
    "NormalizedAnswer",
    "SchemaError",
    "builder_metadata",
    "compatible_type_group",
    "default_settings",
    "email_domain_allowed",
    "format_us_phone",
    "get_field_type",
    "is_empty",
    "is_question",
    "normalize_answer",
    "public_items",
    "question_items",
    "resolved_config",
    "us_phone_e164",
    "validate_items",
    "validate_settings",
]
