"""JSON metadata for the admin form builder (``window.DYNAMIC_FORM_BUILDER.fieldTypes``)."""

import copy

from .base import (
    ACCOUNT_ACCESS_MODES,
    CATEGORY_LABELS,
    ERROR_MESSAGE_MAX,
    HELP_TEXT_MAX,
    ITEM_ID_PATTERN,
    LABEL_MAX,
    MAX_DOMAINS,
    MAX_ITEMS,
    MAX_OPTIONS,
    OPTION_ID_PATTERN,
    OPTION_LABEL_MAX,
    PLACEHOLDER_MAX,
    RESERVED_IDS,
    TEXT_MAX,
    ConfigKey,
    FieldType,
)
from .catalog import FIELD_TYPES, PROFILE_FIELD_LABELS, PROFILE_FIELD_MAP


def _config_entry(spec: ConfigKey) -> dict:
    entry = {
        "key": spec.key,
        "label": spec.label,
        "kind": spec.kind,
        "default": spec.default_value(),
        "required": spec.required,
        "help": spec.help,
    }
    if spec.min is not None:
        entry["min"] = spec.min
    if spec.max is not None:
        entry["max"] = spec.max
    if spec.choices:
        entry["choices"] = [{"value": value, "label": label} for value, label in spec.choices]
    if spec.max_length is not None:
        entry["max_length"] = spec.max_length
    if spec.max_items is not None:
        entry["max_items"] = spec.max_items
    if spec.format:
        entry["format"] = spec.format
    return entry


def _field_type_entry(field_type: FieldType) -> dict:
    profile_field = field_type.profile_fields[0] if field_type.profile_fields else None
    return {
        "type": field_type.type,
        "label": field_type.label,
        "description": field_type.description,
        "category": field_type.category,
        "category_label": CATEGORY_LABELS[field_type.category],
        "has_answer": field_type.has_answer,
        "supports_placeholder": field_type.supports_placeholder,
        "supports_default": field_type.supports_default,
        "default_kind": field_type.default_kind,
        "supports_source": field_type.supports_source,
        "profile_field": profile_field,
        "profile_field_label": PROFILE_FIELD_LABELS.get(profile_field) if profile_field else None,
        "supports_verification": field_type.supports_verification,
        "export_group": field_type.export_group,
        "layout_fields": list(field_type.layout_fields),
        "required_layout_fields": list(field_type.required_layout_fields),
        "config": [_config_entry(spec) for spec in field_type.config_spec],
        "checks": [copy.deepcopy(getattr(check, "rule", {"rule": "custom"})) for check in field_type.checks],
    }


def builder_metadata() -> dict:
    """Everything the builder needs to render type palettes, config inputs and client-side checks."""
    return {
        "field_types": [_field_type_entry(field_type) for field_type in FIELD_TYPES.values()],
        "categories": [{"key": key, "label": label} for key, label in CATEGORY_LABELS.items()],
        "profile_fields": [
            {"type": type_, "profile_field": field, "label": PROFILE_FIELD_LABELS[field]}
            for type_, field in PROFILE_FIELD_MAP.items()
        ],
        "account_access_modes": list(ACCOUNT_ACCESS_MODES),
        "limits": {
            "items": MAX_ITEMS,
            "options": MAX_OPTIONS,
            "domains": MAX_DOMAINS,
            "label": LABEL_MAX,
            "help_text": HELP_TEXT_MAX,
            "text": TEXT_MAX,
            "placeholder": PLACEHOLDER_MAX,
            "error_message": ERROR_MESSAGE_MAX,
            "option_label": OPTION_LABEL_MAX,
        },
        "patterns": {"item_id": ITEM_ID_PATTERN, "option_id": OPTION_ID_PATTERN},
        "reserved_ids": sorted(RESERVED_IDS),
        "sources": [
            {"value": "user_input", "label": "Respondent enters a value"},
            {"value": "member_profile", "label": "Filled from the respondent's account"},
        ],
        "verification_modes": [
            {"value": "none", "label": "No verification"},
            {"value": "required", "label": "Require a verification code"},
        ],
    }
