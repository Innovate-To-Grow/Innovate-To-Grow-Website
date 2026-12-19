"""The public definition of a published form (``GET dynamic-forms/<slug>/``, DESIGN 5.1).

The same JSON for everyone (it is publicly cacheable): the published version's title and description (versioned like
the questions), its questions only while the form is open, its status and schedule, the access rules and the
respondent-facing settings. Never the draft, grants, the owner, response counts or any private setting.
"""

from apps.dynamic_forms.constants import MEMBER_ACCESS_MODES, AccessMode, FormStatus
from apps.dynamic_forms.services.cms_link.placements import live_url
from apps.dynamic_forms.services.lifecycle import effective_status
from apps.dynamic_forms.services.schema import public_items
from apps.dynamic_forms.services.submissions.common.errors import not_found
from apps.dynamic_forms.services.submissions.common.gate import current_version, find_form
from apps.dynamic_forms.services.submissions.common.versions import (
    iso,
    version_items,
    version_ref,
    version_settings,
    version_text,
)


def _public_settings(settings: dict) -> dict:
    confirmation = settings.get("confirmation") if isinstance(settings.get("confirmation"), dict) else {}
    limit = settings.get("submission_limit") if isinstance(settings.get("submission_limit"), dict) else {}
    return {
        "confirmation_type": confirmation.get("type") or "message",
        "allow_save_resume": settings.get("allow_save_resume") is True,
        "allow_response_editing": settings.get("allow_response_editing") is True,
        "edit_window_hours": settings.get("edit_window_hours"),
        "max_total_upload_mb": settings.get("max_total_upload_mb"),
        "submission_limit_mode": limit.get("mode") or "multiple",
        "submission_limit_field_id": limit.get("field_id"),
    }


def _access(form) -> dict:
    restricted = form.access_mode == AccessMode.RESTRICTED
    domains = [domain for domain in form.allowed_email_domains or [] if isinstance(domain, str)] if restricted else []
    return {
        "mode": form.access_mode,
        "requires_login": form.access_mode in MEMBER_ACCESS_MODES,
        "allowed_email_domains": domains,
    }


def form_definition(slug) -> dict:
    form = find_form(slug)
    availability = effective_status(form)
    if availability.status == FormStatus.DRAFT:
        raise not_found()
    version = current_version(form)
    is_open = availability.status == FormStatus.OPEN
    return {
        "id": str(form.pk),
        "slug": form.slug,
        "title": version_text(version, form, "title"),
        "description": version_text(version, form, "description"),
        "status": availability.status,
        "status_reason": availability.reason,
        "opens_at": iso(form.opens_at),
        "closes_at": iso(form.closes_at),
        "closed_message": form.closed_message,
        "access": _access(form),
        "version": version_ref(version),
        "items": public_items(version_items(version)) if is_open else [],
        "settings": _public_settings(version_settings(version)),
        "standalone_url": f"/forms/{form.slug}" if form.allow_standalone_page else None,
        "live_url": live_url(form),
    }
