"""What the builder page's template needs: ``window.DYNAMIC_FORM_BUILDER`` (the contract in the builder's
``boot.js``), the hidden draft fields' values and the Responses tab.

After a failed save the page shows what was posted (questions included) and counts as unsaved; after a refused
stale save the hidden revision moves to the current one, so saving again (after review) replaces the newer draft.
"""

import json

from django.conf import settings as django_settings
from django.core.serializers.json import DjangoJSONEncoder

from apps.core.utils.json_helpers import safe_json

from ...constants import ResponseStatus
from ...services.exports.requests import can_export_any
from ...services.lifecycle.rules import published_items
from ...services.schema import builder_metadata, default_settings
from ..common import export_request_url, has, local_time, response_change_url, responses_url
from .draft_fields import initial_from_settings, settings_from_cleaned, stored_items

PREVIEW_PATH = "/_block-preview"
LATEST_LIMIT = 5


def _posted_revision(value, fallback: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return fallback


def _draft_values(request, obj, form, can_edit: bool) -> tuple[str, int]:
    posted = request.method == "POST" and can_edit
    if posted:
        schema_text = request.POST.get("draft_schema", "")
    else:
        schema_text = json.dumps({"items": stored_items(obj)}, cls=DjangoJSONEncoder, ensure_ascii=False)
    if getattr(form, "stale", False):
        revision = form.current_revision
    elif posted:
        revision = _posted_revision(request.POST.get("draft_revision"), obj.draft_revision)
    else:
        revision = obj.draft_revision
    return schema_text, revision


def builder_config(request, obj, form, *, can_edit: bool) -> dict:
    """The ``window.DYNAMIC_FORM_BUILDER`` object."""
    settings = obj.draft_settings if isinstance(obj.draft_settings, dict) and obj.draft_settings else None
    if can_edit and request.method == "POST" and form is not None and form.errors:
        # Preserve valid edits in the fallback used when a setting has no editable control.
        settings = settings_from_cleaned({**initial_from_settings(settings), **form.cleaned_data})
    config = {
        "schemaTextareaId": "id_draft_schema",
        "settingsTextareaId": "id_draft_settings",
        "rootId": "dynamic-form-builder",
        "fieldTypes": builder_metadata()["field_types"],
        "errors": dict(getattr(form, "builder_errors", {}) or {}) if can_edit else {},
        "readOnly": not can_edit,
        "preview": {
            "frontendUrl": (getattr(django_settings, "FRONTEND_URL", "") or "").rstrip("/"),
            "path": PREVIEW_PATH,
            "formSlug": obj.slug,
            "title": obj.title,
            "description": obj.description,
            "accessMode": obj.access_mode,
            "settings": settings or default_settings(),
            "formId": str(obj.pk),
            "allowedEmailDomains": list(obj.allowed_email_domains or []),
            "closedMessage": obj.closed_message,
        },
        "idPrefix": "q_",
        "reservedIds": [item["id"] for item in published_items(obj)],
    }
    if request.method == "POST" and form is not None and form.errors:
        config["unsaved"] = True
    return config


def builder_context(request, obj, form, *, can_edit: bool) -> dict:
    schema_text, revision = _draft_values(request, obj, form, can_edit)
    config = builder_config(request, obj, form, can_edit=can_edit)
    return {
        "builder_config_json": safe_json(config, cls=DjangoJSONEncoder),
        "builder_schema_text": schema_text,
        "builder_settings_text": json.dumps(config["preview"]["settings"], cls=DjangoJSONEncoder, ensure_ascii=False),
        "builder_revision": revision,
        "builder_read_only": not can_edit,
    }


def responses_context(request, obj) -> dict:
    """The Responses tab: totals for every Admin; numbers, latest submissions and links with the capabilities."""
    submitted = obj.responses.filter(status=ResponseStatus.SUBMITTED)
    total = submitted.count()
    context = {"responses_total": total, "responses_can_view": has(request, obj, "view_responses")}
    if not context["responses_can_view"]:
        return context
    reviewed = submitted.filter(reviewed=True).count()
    latest = submitted.order_by("-submitted_at", "-number")[:LATEST_LIMIT]
    context.update(
        responses_reviewed=reviewed,
        responses_unreviewed=total - reviewed,
        responses_latest=[
            {
                "number": response.number,
                "submitted_at": local_time(response.submitted_at),
                "respondent": response.respondent_label or "Guest",
                "url": response_change_url(response.pk),
            }
            for response in latest
        ],
        responses_list_url=responses_url(obj.pk),
        responses_export_url=export_request_url(obj.pk) if can_export_any(request.user, obj) else "",
    )
    return context
