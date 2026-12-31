"""JSON endpoints of the CMS page editor's dynamic form picker (any Admin; nothing private):

- ``picker-options/`` → ``{"forms": [...]}``, the same entries as the editor context (``responses_url`` only with
  ``view_responses`` on that form);
- ``preview-definition/?slug=<slug>`` → the form's draft as a public definition with status "open" (the block
  preview renders it without any request to the public API). The definition holds the design only (questions,
  texts, access options, flattened settings), never responses or anything about respondents.
"""

from django.http import HttpResponseNotAllowed, JsonResponse

from ...constants import MEMBER_ACCESS_MODES, AccessMode
from ...models import DynamicForm
from ...services.cms_link.blocks import picker_options
from ...services.lifecycle.rules import normalize_slug
from ...services.schema import default_settings, public_items
from ..form_admin.draft_fields import stored_items

NOT_FOUND = "No dynamic form found with this slug."
PREVIEW_VERSION = {"id": "preview", "number": 0}


def public_settings(settings) -> dict:
    """The flat settings block of the public definition from a draft settings document (DESIGN 3.4)."""
    merged = default_settings()
    if isinstance(settings, dict):
        merged.update({key: value for key, value in settings.items() if key in merged})
    limit = merged["submission_limit"] if isinstance(merged["submission_limit"], dict) else {}
    confirmation = merged["confirmation"] if isinstance(merged["confirmation"], dict) else {}
    return {
        "confirmation_type": confirmation.get("type") or "message",
        "confirmation_message": confirmation.get("message") or "",
        "allow_save_resume": merged["allow_save_resume"] is True,
        "allow_response_editing": merged["allow_response_editing"] is True,
        "edit_window_hours": merged["edit_window_hours"],
        "max_total_upload_mb": merged["max_total_upload_mb"],
        "submission_limit_mode": limit.get("mode") or "multiple",
        "submission_limit_field_id": limit.get("field_id") or None,
    }


def draft_definition(form) -> dict:
    return {
        "id": str(form.pk),
        "slug": form.slug,
        "title": form.title,
        "description": form.description,
        "status": "open",
        "status_reason": "",
        "opens_at": None,
        "closes_at": None,
        "closed_message": form.closed_message,
        "access": {
            "mode": form.access_mode,
            "requires_login": form.access_mode in MEMBER_ACCESS_MODES,
            "allowed_email_domains": [domain for domain in form.allowed_email_domains or [] if isinstance(domain, str)]
            if form.access_mode == AccessMode.RESTRICTED
            else [],
        },
        "version": dict(PREVIEW_VERSION),
        "items": public_items(stored_items(form)),
        "settings": public_settings(form.draft_settings),
        "standalone_url": None,
        "live_url": None,
    }


def _private(response):
    response["Cache-Control"] = "private, no-store"
    return response


def picker_options_response(request):
    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET"])
    return _private(JsonResponse({"forms": picker_options(request)}))


def preview_definition_response(request):
    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET"])
    slug = normalize_slug(request.GET.get("slug"))[:80]
    form = DynamicForm.objects.filter(slug=slug).first() if slug else None
    if form is None:
        return _private(JsonResponse({"detail": NOT_FOUND, "code": "not_found"}, status=404))
    return _private(JsonResponse(draft_definition(form)))
