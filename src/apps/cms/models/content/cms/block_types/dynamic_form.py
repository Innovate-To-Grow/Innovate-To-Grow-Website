"""The ``dynamic_form`` block: a reference to a Dynamic Form (its slug) plus presentation options.

The form, its questions and its responses belong to an app above cms (``apps.dynamic_forms``) that registers a
``BlockExtension`` for this block type from its ``AppConfig.ready()``. cms checks and normalizes the options it owns,
then delegates the form reference to that extension. Page JSON never holds the form definition, responses or
account data: only ``form_slug``, ``show_title``, ``show_description``, ``width`` and ``show_progress``.
"""

import logging
import re

from django.core.exceptions import ValidationError

from .extensions import get_block_extension

logger = logging.getLogger(__name__)

BLOCK_TYPE = "dynamic_form"
WIDTH_CHOICES = ("narrow", "standard", "wide")
BOOLEAN_OPTIONS = ("show_title", "show_description", "show_progress")
OPTION_DEFAULTS = {"show_title": True, "show_description": True, "width": "standard", "show_progress": True}
# A lower-cased form slug (SlugField(max_length=80)) as the site's DynamicFormBlock accepts it: it starts with a letter
# or digit. Anything else could never be shown, so it is refused before the extension's lookup.
FORM_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}$")
UNAVAILABLE_MESSAGE = "Dynamic forms are not available on this site."


def normalized_form_slug(value) -> str:
    """The canonical (stripped, lower-case) form slug, or "" when ``value`` is not text."""
    return value.strip().lower() if isinstance(value, str) else ""


def validate_dynamic_form_block(data) -> None:
    """Raise ``ValidationError`` unless ``data`` names an existing form with well-formed options."""
    if not isinstance(data, dict):
        raise ValidationError(f"Block type '{BLOCK_TYPE}': block data must be an object.")
    _validate_form_slug(data.get("form_slug"))
    for key in BOOLEAN_OPTIONS:
        if key in data and not isinstance(data[key], bool):
            raise ValidationError(f"Block type '{BLOCK_TYPE}': '{key}' must be true or false.")
    if "width" in data and data["width"] not in WIDTH_CHOICES:
        raise ValidationError(f"Block type '{BLOCK_TYPE}': 'width' must be one of {', '.join(WIDTH_CHOICES)}.")

    extension = get_block_extension(BLOCK_TYPE)
    if extension is None:
        raise ValidationError(UNAVAILABLE_MESSAGE)
    # The extension sees the canonical data that would be stored (lower-case slug, known keys only).
    extension.validate(normalize_dynamic_form_options(data))


def _validate_form_slug(value) -> None:
    if value is not None and not isinstance(value, str):
        raise ValidationError(f"Block type '{BLOCK_TYPE}': 'form_slug' must be text.")
    slug = normalized_form_slug(value)
    if not slug:
        raise ValidationError(
            f"Block type '{BLOCK_TYPE}' requires a form. Pick one under 'Form', "
            "or create it under CMS > Dynamic Forms first."
        )
    if not FORM_SLUG_RE.match(slug):
        raise ValidationError(
            f"Block type '{BLOCK_TYPE}': '{slug[:80]}' is not a form slug "
            "(up to 80 letters, numbers, hyphens or underscores, starting with a letter or number)."
        )


def normalize_dynamic_form_options(data) -> dict:
    """cms's own normalization; never raises.

    Keeps only the known keys (so preview-only data such as ``preview_definition`` is never stored), lower-cases
    and strips the slug and fills every missing or malformed option with its default. Non-dict data (only seen
    from callers that normalize unvalidated input) is returned unchanged.
    """
    if not isinstance(data, dict):
        return data
    normalized = {"form_slug": normalized_form_slug(data.get("form_slug"))}
    for key in BOOLEAN_OPTIONS:
        value = data.get(key)
        normalized[key] = value if isinstance(value, bool) else OPTION_DEFAULTS[key]
    width = data.get("width")
    normalized["width"] = width if isinstance(width, str) and width in WIDTH_CHOICES else OPTION_DEFAULTS["width"]
    return normalized


def normalize_dynamic_form_block_data(data) -> dict:
    """Storage normalization: cms's normalization, then the registered extension's (if it has one)."""
    normalized = normalize_dynamic_form_options(data)
    extension = get_block_extension(BLOCK_TYPE)
    if extension is None or extension.normalize is None or not isinstance(normalized, dict):
        return normalized
    try:
        result = extension.normalize(dict(normalized))
    except Exception:  # noqa: BLE001 - normalization also runs on unvalidated input and must never raise.
        logger.exception("The %s block extension failed to normalize block data.", BLOCK_TYPE)
        return normalized
    return result if isinstance(result, dict) else normalized
