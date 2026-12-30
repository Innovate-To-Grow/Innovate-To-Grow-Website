"""Block data validation."""

import uuid

from django.core.exceptions import ValidationError

from apps.cms.services.sanitization.sanitize import validate_safe_url

from .choices import BLOCK_SCHEMAS
from .dynamic_form import normalize_dynamic_form_block_data, validate_dynamic_form_block
from .embed import normalize_embed_widget_block_data, validate_embed_block, validate_embed_widget_block

_EDITOR_TEXT_FIELDS = {
    "contact_info": ("intro",),
    "proposal_cards": ("background_label", "problem_label", "objectives_label", "expand_label", "collapse_label"),
    "sponsor_wall": ("year_heading",),
}


def validate_block_data(block_type, data):
    """Validate block data against its type schema."""
    if block_type not in BLOCK_SCHEMAS:
        raise ValidationError(f"Unknown block type: {block_type}")
    _require_object(block_type, data)

    schema = BLOCK_SCHEMAS[block_type]
    for field in schema["required"]:
        if field not in data:
            raise ValidationError(f"Block type '{block_type}' requires field '{field}'.")

    for field in _EDITOR_TEXT_FIELDS.get(block_type, ()):
        if field in data and not isinstance(data[field], str):
            raise ValidationError(f"Block type '{block_type}': '{field}' must be text.")
    if block_type == "proposal_cards" and not isinstance(data.get("open_first", True), bool):
        raise ValidationError("Block type 'proposal_cards': 'open_first' must be true or false.")
    if block_type in ("sponsor_wall", "sponsor_custom_wall") and not isinstance(
        data.get("show_without_logo", True), bool
    ):
        raise ValidationError(f"Block type '{block_type}': 'show_without_logo' must be true or false.")
    if block_type == "sponsor_custom_wall":
        _validate_sponsor_custom_wall(data)
    if block_type == "link_list":
        _validate_item_urls(data, prefix="Link")
    if block_type == "navigation_grid":
        _validate_item_urls(data, prefix="Navigation item")
    if block_type == "contact_info":
        _validate_contact_info_urls(data)
    if block_type == "embed":
        validate_embed_block(data)
    if block_type == "embed_widget":
        validate_embed_widget_block(data)
    if block_type == "dynamic_form":
        validate_dynamic_form_block(data)


def _require_object(block_type, data):
    """Block data is a JSON object. Text that spells one (a JSON string) would otherwise pass: ``field in data`` is a
    substring test on text, and the page would serve a block the site cannot render."""
    if not isinstance(data, dict):
        raise ValidationError(f"Block type '{block_type}': data must be a JSON object, not {_json_kind(data)}.")


def _json_kind(value) -> str:
    if isinstance(value, str):
        return "text"
    if isinstance(value, list | tuple):
        return "a list"
    if value is None:
        return "null"
    return "true or false" if isinstance(value, bool) else "a number"


def normalize_block_data_for_storage(block_type, data):
    """Return normalized block data for persistence after validation."""
    if block_type == "embed_widget":
        return normalize_embed_widget_block_data(data)
    if block_type == "sponsor_custom_wall":
        return _normalize_sponsor_custom_wall(data)
    if block_type == "dynamic_form":
        return normalize_dynamic_form_block_data(data)
    return data


def _normalize_sponsor_custom_wall(data):
    """Each year and sponsor once, ids in the canonical form ``str(pk)`` that the site and merges compare against."""
    # Some callers (the assistant's page preview) normalize unvalidated data: leave anything malformed as it is.
    if not isinstance(data, dict):
        return data
    normalized = dict(data)
    years = data.get("years")
    if isinstance(years, list) and all(isinstance(year, int) for year in years):
        normalized["years"] = list(dict.fromkeys(years))
    sponsor_ids = data.get("sponsor_ids")
    if isinstance(sponsor_ids, list) and all(_is_uuid(item) for item in sponsor_ids):
        normalized["sponsor_ids"] = list(dict.fromkeys(str(uuid.UUID(item)) for item in sponsor_ids))
    return normalized


def _validate_sponsor_custom_wall(data):
    """``years`` (whole years of the sponsor wall) and ``sponsor_ids`` (single sponsors) are both optional lists."""
    heading = data.get("heading", "")
    if not isinstance(heading, str):
        raise ValidationError("Block type 'sponsor_custom_wall': 'heading' must be text.")

    years = data.get("years", [])
    if not isinstance(years, list):
        raise ValidationError("Block type 'sponsor_custom_wall': 'years' must be a list.")
    for year in years:
        # bool is an int subclass: reject it explicitly.
        if isinstance(year, bool) or not isinstance(year, int) or not 1990 <= year <= 2100:
            raise ValidationError(f"Block type 'sponsor_custom_wall': {year!r} is not a year between 1990 and 2100.")

    sponsor_ids = data.get("sponsor_ids", [])
    if not isinstance(sponsor_ids, list):
        raise ValidationError("Block type 'sponsor_custom_wall': 'sponsor_ids' must be a list.")
    for sponsor_id in sponsor_ids:
        if not _is_uuid(sponsor_id):
            raise ValidationError(f"Block type 'sponsor_custom_wall': {sponsor_id!r} is not a sponsor id.")


def _is_uuid(value):
    if not isinstance(value, str):
        return False
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


def _validate_item_urls(data, *, prefix):
    items = data.get("items", [])
    if not isinstance(items, list):
        return
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        url = item.get("url", "")
        if url and not validate_safe_url(url):
            raise ValidationError(
                f"{prefix} #{index + 1}: URL uses an unsafe scheme. Only http, https, mailto, and tel URLs are allowed."
            )


def _validate_contact_info_urls(data):
    items = data.get("items", [])
    if not isinstance(items, list):
        return
    for index, item in enumerate(items):
        if not isinstance(item, dict) or item.get("type") not in ("url", "link"):
            continue
        value = item.get("value", "")
        if value and not validate_safe_url(value):
            raise ValidationError(
                f"Contact item #{index + 1}: URL uses an unsafe scheme. "
                "Only http, https, mailto, and tel URLs are allowed."
            )
