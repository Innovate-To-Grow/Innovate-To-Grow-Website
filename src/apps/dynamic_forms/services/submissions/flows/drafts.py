"""Saved progress (``GET|PUT|DELETE dynamic-forms/<slug>/draft/``, DESIGN 5.5): one private draft per member and form.

Only for forms whose CURRENT version allows save and resume (which requires a signed-in respondent). A draft is
checked for shape only: answers to unknown questions are dropped, verification proofs and account-linked values
are never kept (the account is read again on resume), and the stored document is at most 200 KB. A draft is never
a response: it has no number, is not counted, exported or shown to admins, and is deleted on submit.
"""

import json
import math
import uuid

from django.db import transaction

from apps.dynamic_forms.constants import ResponseStatus
from apps.dynamic_forms.services.submissions.answers.files import restore_draft_files
from apps.dynamic_forms.services.submissions.common.errors import FormApiError, conflict, invalid_request, not_found
from apps.dynamic_forms.services.submissions.common.gate import (
    current_version,
    find_form,
    lock_form,
    require_access,
    require_open,
    require_version,
)
from apps.dynamic_forms.services.submissions.common.principal import links_member, principal_for_request
from apps.dynamic_forms.services.submissions.common.versions import (
    is_member_profile,
    iso,
    questions_by_id,
    requires_verification,
    version_items,
    version_settings,
)

DRAFT_FORMAT = "draft"
MAX_DRAFT_BYTES = 200 * 1024
MAX_TEXT_LENGTH = 20_000
MAX_LIST_LENGTH = 100
MAX_ID_LENGTH = 64
UNAVAILABLE_DETAIL = "Saving progress is not available for this form."
TOO_LARGE_DETAIL = "Your saved progress is too large. Shorten some answers and try again."


def _text(value) -> bool:
    return isinstance(value, str) and len(value) <= MAX_TEXT_LENGTH


def _plain(value):
    """``value`` when it has the shape of a typed answer (text, number, yes/no, list of ids, name parts), else None."""
    if value is None or isinstance(value, bool) or _text(value):
        return value
    if isinstance(value, int | float):
        return value if math.isfinite(value) else None
    if isinstance(value, list):
        return value if len(value) <= MAX_LIST_LENGTH and all(_text(entry) for entry in value) else None
    if isinstance(value, dict):
        return value if set(value) <= {"first", "middle", "last"} and all(map(_text, value.values())) else None
    return None


def _contact_choice(raw):
    """``{"contact_id": <canonical uuid> | None}`` of an account contact choice; None for any other shape (the
    contact itself is checked when the form is submitted)."""
    contact_id = raw.get("contact_id") if isinstance(raw, dict) else ""
    if contact_id is None:
        return {"contact_id": None}
    if not isinstance(contact_id, str) or len(contact_id) > MAX_ID_LENGTH:
        return None
    try:
        return {"contact_id": str(uuid.UUID(contact_id))}
    except ValueError:
        return None


def _draft_value(item: dict, raw):
    if is_member_profile(item):
        return _contact_choice(raw) if item.get("type") in ("email", "phone") else None
    if requires_verification(item) and isinstance(raw, dict):
        value = raw.get("value")
        return {"value": value} if _text(value) else None
    return _plain(raw)


def clean_draft_answers(items, answers) -> dict:
    """The storable part of ``answers``: known questions only, without proofs or account-linked values."""
    if not isinstance(answers, dict):
        raise invalid_request("Answers must be an object keyed by question id.")
    questions = questions_by_id(items)
    cleaned = {}
    for item_id, raw in answers.items():
        item = questions.get(item_id)
        if item is None:
            continue
        value = _draft_value(item, raw)
        # An explicit null clears a default. Missing questions and malformed values get no entry.
        if value is not None or (raw is None and not is_member_profile(item)):
            cleaned[item_id] = value
    if len(json.dumps(cleaned, ensure_ascii=False).encode()) > MAX_DRAFT_BYTES:
        raise FormApiError("draft_too_large", TOO_LARGE_DETAIL)
    return cleaned


def draft_values(draft) -> dict:
    stored = draft.answers if isinstance(draft.answers, dict) else {}
    values = stored.get("values")
    return dict(values) if isinstance(values, dict) else {}


def draft_body(form, draft) -> dict:
    answers = draft_values(draft)
    files, unavailable = restore_draft_files(form, draft, answers)
    body = {"answers": answers, "updated_at": iso(draft.updated_at), "version_id": str(draft.version_id)}
    if files:
        body["files"] = files
    if unavailable:
        body["unavailable_file_fields"] = unavailable
    return body


def find_draft(form, member, *, lock: bool = False):
    from apps.dynamic_forms.models import DynamicFormResponse

    queryset = DynamicFormResponse.objects.filter(form=form, member=member, status=ResponseStatus.DRAFT)
    return (queryset.select_for_update() if lock else queryset.select_related("version")).first()


def _draft_form(request, slug):
    form = find_form(slug)
    principal = principal_for_request(request)
    settings = version_settings(current_version(form))
    if settings.get("allow_save_resume") is not True or not links_member(form, principal):
        raise not_found(UNAVAILABLE_DETAIL)
    return form, principal


def get_draft(request, slug) -> dict:
    form, principal = _draft_form(request, slug)
    draft = find_draft(form, principal.member)
    if draft is None:
        raise not_found("No progress has been saved for this form.")
    return draft_body(form, draft)


def save_draft(request, slug, data: dict) -> dict:
    """Create or replace the member's draft unless this submission attempt already succeeded."""
    from apps.dynamic_forms.models import DynamicFormResponse

    form, principal = _draft_form(request, slug)
    member = principal.member
    with transaction.atomic():
        form = lock_form(form)
        require_open(form)
        require_access(form, principal)
        version = require_version(form, data["version_id"])
        # Submission deletes the draft under this same lock. A delayed save must not recreate it or
        # overwrite a later attempt. Older clients may omit the key.
        if (key := data.get("submission_key")) and DynamicFormResponse.objects.filter(
            form=form, member=member, status=ResponseStatus.SUBMITTED, submission_key=key
        ).exists():
            raise conflict("already_submitted", "This response has already been submitted.")
        document = {"format": DRAFT_FORMAT, "values": clean_draft_answers(version_items(version), data["answers"])}
        draft = find_draft(form, member, lock=True)
        if draft is None:
            draft = DynamicFormResponse.objects.create(
                form=form,
                version=version,
                status=ResponseStatus.DRAFT,
                member=member,
                member_ref=member.pk,
                answers=document,
            )
        else:
            draft.version = version
            draft.answers = document
            draft.save(update_fields=["version", "answers", "updated_at"])
    return draft_body(form, draft)


def delete_draft(request, slug) -> None:
    """Discard the member's draft (nothing to discard is not an error)."""
    form, principal = _draft_form(request, slug)
    draft = find_draft(form, principal.member)
    if draft is not None:
        draft.delete()
