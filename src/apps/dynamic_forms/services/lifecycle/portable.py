"""Portable form files: export a form's design to JSON and import it as a new draft (for example into another
environment before importing a CMS page that places it).

Only the design travels: slug, title, texts, access options, draft questions and draft settings. Responses, files,
versions, grants and the schedule never do.
"""

import copy

from django.core.exceptions import ValidationError
from django.db import transaction

from ...constants import PORTABLE_FORMAT, PORTABLE_VERSION, AccessMode, AuditAction
from .drafts import DraftInvalidError, register_new_form, validate_draft_payload
from .errors import FormImportError
from .rules import normalize_slug

TEXT_FIELDS = ("description", "closed_message")


def export_form(form) -> dict:
    return {
        "format": PORTABLE_FORMAT,
        "version": PORTABLE_VERSION,
        "slug": form.slug,
        "title": form.title,
        "description": form.description,
        "access_mode": form.access_mode,
        "allowed_email_domains": list(form.allowed_email_domains or []),
        "allow_standalone_page": form.allow_standalone_page,
        "closed_message": form.closed_message,
        # Copies: callers serialize or edit the export without touching the form instance.
        "schema": copy.deepcopy(form.draft_schema or {}),
        "settings": copy.deepcopy(form.draft_settings or {}),
    }


def _require(condition, message, field="__all__"):
    if not condition:
        raise FormImportError(message, code="invalid_file", errors={field: [message]})


def _form_fields(data) -> dict:
    _require(isinstance(data, dict), "The file is not a dynamic form export.")
    _require(data.get("format") == PORTABLE_FORMAT, "The file is not a dynamic form export.", "format")
    _require(data.get("version") == PORTABLE_VERSION, "This export version is not supported.", "version")
    _require(isinstance(data.get("slug"), str), "The export has no slug.", "slug")
    _require(isinstance(data.get("title"), str) and data["title"].strip(), "The export has no title.", "title")
    access_mode = data.get("access_mode", AccessMode.PUBLIC)
    _require(access_mode in AccessMode.values, "The export has an unknown access mode.", "access_mode")
    standalone = data.get("allow_standalone_page", True)
    _require(isinstance(standalone, bool), "allow_standalone_page must be true or false.", "allow_standalone_page")
    fields = {
        "slug": normalize_slug(data["slug"]),
        "title": data["title"].strip(),
        "access_mode": access_mode,
        "allow_standalone_page": standalone,
        "allowed_email_domains": data.get("allowed_email_domains") or [],
    }
    for name in TEXT_FIELDS:
        value = data.get(name, "")
        _require(isinstance(value, str), f"{name} must be text.", name)
        fields[name] = value
    return fields


def _design(data) -> tuple[list, dict]:
    schema = data.get("schema") or {}
    settings = data.get("settings") or {}
    _require(isinstance(schema, dict) and isinstance(schema.get("items", []), list), "The questions are malformed.")
    _require(isinstance(settings, dict), "The settings are malformed.", "settings")
    return schema.get("items", []), settings


def import_form(data, actor):
    """Create a new draft from an exported dict; the slug must be free. Raises ``FormImportError``."""
    from apps.dynamic_forms.models import DynamicForm

    fields = _form_fields(data)
    items, settings = _design(data)
    with transaction.atomic():
        if DynamicForm.objects.filter(slug=fields["slug"]).exists():
            message = f"A form with the slug '{fields['slug']}' already exists. Rename or delete it first."
            raise FormImportError(message, code="slug_taken", errors={"slug": [message]})
        form = DynamicForm(**fields)
        try:
            form.full_clean()
        except ValidationError as exc:
            raise FormImportError(
                "The form's details are not valid.", code="invalid_form", errors=exc.message_dict
            ) from exc
        try:
            normalized, normalized_settings = validate_draft_payload(
                form, items=items, settings=settings, access_mode=fields["access_mode"]
            )
        except DraftInvalidError as exc:
            message = "The form's questions or settings are not valid."
            raise FormImportError(message, code="invalid_draft", errors=exc.errors) from exc
        form.draft_schema = {"items": normalized}
        form.draft_settings = normalized_settings
        form.save()
        register_new_form(form, actor, action=AuditAction.FORM_IMPORTED, details={"items": len(normalized)})
    return form
