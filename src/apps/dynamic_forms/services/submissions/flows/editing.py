"""A signed-in member's own submitted response (``GET|PUT dynamic-forms/<slug>/responses/<id>/``, DESIGN 5.4).

Only the member the response is LINKED to may read or edit it (anyone else gets a 404, so ids cannot be probed;
guest responses are never reachable here). An edit is allowed while the current version allows editing, the edit
window is open and the form is open; it is validated against the CURRENT published version, keeps an unchanged,
previously verified contact verified, and stores the replaced answers as a revision.
"""

from django.db import transaction
from django.utils import timezone

from apps.dynamic_forms.constants import AuditAction, EditorKind, ResponseStatus
from apps.dynamic_forms.services.answers import build_answers_snapshot, document_entries, snapshot_files
from apps.dynamic_forms.services.lifecycle import record
from apps.dynamic_forms.services.schema import get_field_type
from apps.dynamic_forms.services.submissions.answers.context import AnswerContext
from apps.dynamic_forms.services.submissions.answers.validate import validate_answers
from apps.dynamic_forms.services.submissions.common.errors import conflict, not_found
from apps.dynamic_forms.services.submissions.common.gate import (
    current_version,
    find_form,
    lock_form,
    require_access,
    require_open,
    require_supported,
    require_version,
)
from apps.dynamic_forms.services.submissions.common.principal import principal_for_request
from apps.dynamic_forms.services.submissions.common.results import (
    can_edit,
    limit_key,
    respondent_label,
    response_availability,
    result_body,
)
from apps.dynamic_forms.services.submissions.common.versions import (
    iso,
    version_items,
    version_ref,
    version_settings,
)
from apps.dynamic_forms.services.uploads.access.binding import attach_uploads

from .submit import check_limit, consume_or_refuse, save_new

NOT_FOUND_DETAIL = "This response is not available."
EDIT_CLOSED_DETAIL = "This response can no longer be edited."


def _own_response(form, member, response_id, *, lock: bool = False):
    from apps.dynamic_forms.models import DynamicFormResponse

    queryset = DynamicFormResponse.objects.filter(
        pk=response_id, form=form, status=ResponseStatus.SUBMITTED, member=member
    )
    if lock:
        # Lock the response row only, not the shared version row the select_related join reads.
        queryset = queryset.select_for_update(of=("self",))
    response = queryset.select_related("version").first()
    if response is None:
        raise not_found(NOT_FOUND_DETAIL)
    return response


def _account_contact_id(member, entry: dict) -> str | None:
    """The member's contact holding an account-linked answer's value (the snapshot never stores contact ids)."""
    from apps.authn.models import ContactEmail, ContactPhone

    value = entry.get("value")
    if entry.get("type") == "email":
        contact = ContactEmail.objects.filter(member=member, email_address__iexact=value).first()
    else:
        contact = ContactPhone.objects.filter(member=member, phone_number=value).first()
    return str(contact.pk) if contact is not None else None


def encoded_answers(response, member) -> dict:
    """The stored answers in the submit encoding: typed values as stored, account contacts as ``{"contact_id"}``
    (when the member still owns one with that value); other account values are read from the account again."""
    answers = {}
    for entry in document_entries(response.answers):
        value = entry.get("value")
        if entry.get("source") == "member_profile" and entry.get("type") in ("email", "phone"):
            contact_id = _account_contact_id(member, entry) if value is not None else None
            if value is None or contact_id is not None:
                answers[entry["id"]] = {"contact_id": contact_id}
        elif entry.get("source") != "member_profile":
            # Preserve blanks even if the publisher added a default after this response was submitted.
            field_type = get_field_type(entry.get("type"))
            if value is not None or (field_type and field_type.supports_default):
                answers[entry["id"]] = value
    return answers


def own_response_body(request, slug, response_id) -> dict:
    """Return the response's version and file metadata alongside current form and edit availability."""
    form = find_form(slug)
    response = _own_response(form, request.user, response_id)
    settings = version_settings(current_version(form))
    form_open, editable = response_availability(form, response, settings)
    return {
        "id": str(response.pk),
        "number": response.number,
        "answers": encoded_answers(response, request.user),
        "verified_fields": [
            entry["id"]
            for entry in document_entries(response.answers)
            if entry.get("source") == "user_input" and entry.get("verified") is True
        ],
        "files": snapshot_files(response.answers),
        "version": version_ref(response.version),
        "editable_until": iso(response.edit_until),
        "can_edit": editable,
        "form_open": form_open,
    }


def _store_revision(response, member) -> None:
    from apps.dynamic_forms.models import DynamicFormResponseRevision

    DynamicFormResponseRevision.objects.create(
        response=response,
        number=response.revision,
        version_id=response.version_id,
        answers=response.answers,
        edited_by=member,
        editor_kind=EditorKind.RESPONDENT,
    )


def update_own_response(request, slug, response_id, data: dict) -> tuple[dict, int]:
    """Replace the answers of the member's own response; ``(result body, 200)``. ``data``: ``version_id``,
    ``answers``."""
    form = find_form(slug)
    principal = principal_for_request(request)
    member = principal.member
    with transaction.atomic():
        form = lock_form(form)
        response = _own_response(form, member, response_id, lock=True)
        require_open(form)
        require_access(form, principal)
        if not can_edit(form, response, version_settings(current_version(form))):
            raise conflict("edit_not_allowed", EDIT_CLOSED_DETAIL)
        version = require_version(form, data["version_id"])
        require_supported(form, version)
        items, settings = version_items(version), version_settings(version)
        ctx = AnswerContext(form, version, items, settings, principal, editing=response, now=timezone.now())
        plan = validate_answers(ctx, data["answers"])
        consume_or_refuse(plan, form=form, version=version, principal=principal)
        key = limit_key(settings, member=member, values=plan.values)
        check_limit(form, key, principal, exclude=response)
        _store_revision(response, member)
        document = build_answers_snapshot(items, plan.values, plan.extras)
        response.answers = document
        response.version = version
        response.revision += 1
        response.limit_key = key
        response.respondent_label = respondent_label(document, linked_member=member)
        save_new(
            response, update_fields=["answers", "version", "revision", "limit_key", "respondent_label", "updated_at"]
        )
        attach_uploads(plan.uploads, response)
        record(
            AuditAction.RESPONSE_EDITED,
            actor=member,
            form=form,
            target_ref=response.pk,
            details={"revision": response.revision, "editor": EditorKind.RESPONDENT.value},
        )
        return result_body(form, response), 200
