"""Submitting a response (``POST dynamic-forms/<slug>/responses/``, DESIGN 5.3).

Everything happens in ONE transaction holding the form's row lock (``select_for_update``): the idempotency check,
the form's status, access, version and placement, answer validation, consuming the verification proofs, the
submission limit, capacity, numbering, attaching the uploads and deleting the member's draft. A refused submission
rolls all of it back, so a proof or upload is only spent by the response that uses it. Submitting never writes to
the member's account and never starts jobs or external syncs.
"""

from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.dynamic_forms.constants import ResponseStatus
from apps.dynamic_forms.services.answers import build_answers_snapshot
from apps.dynamic_forms.services.cms_link.placements import resolve_placement
from apps.dynamic_forms.services.submissions.answers.context import AnswerContext
from apps.dynamic_forms.services.submissions.answers.validate import validate_answers
from apps.dynamic_forms.services.submissions.common.errors import (
    answers_error,
    conflict,
    invalid_request,
    submission_conflict,
)
from apps.dynamic_forms.services.submissions.common.gate import (
    find_form,
    lock_form,
    require_access,
    require_open,
    require_supported,
    require_version,
)
from apps.dynamic_forms.services.submissions.common.principal import (
    links_member,
    owner_fields,
    owns,
    principal_for_request,
)
from apps.dynamic_forms.services.submissions.common.results import limit_key, respondent_label, result_body
from apps.dynamic_forms.services.submissions.common.versions import version_items, version_settings
from apps.dynamic_forms.services.uploads.access.binding import attach_uploads
from apps.dynamic_forms.services.verification.proofs import consume_claims

PLACEMENT_DETAIL = "This form cannot be submitted from here. Reload the page and try again."
ALREADY_SUBMITTED_DETAIL = "A response has already been submitted for this form."
ROUTE_MAX_LENGTH = 200
TITLE_MAX_LENGTH = 300


def _replay(form, principal, submission_key):
    """The response a retry of ``submission_key`` already created (200 replay), or ``None`` for a new key.

    A key used by another respondent, or by a draft, is a 409 ``submission_conflict``."""
    from apps.dynamic_forms.models import DynamicFormResponse

    existing = DynamicFormResponse.objects.filter(form=form, submission_key=submission_key).first()
    if existing is None:
        return None
    if existing.status == ResponseStatus.SUBMITTED and owns(existing, form, principal):
        return existing
    raise submission_conflict()


def check_limit(form, key, principal, *, exclude=None) -> None:
    """409 ``already_submitted`` when a submitted response holds ``key`` (``response_id`` only for the caller's own)."""
    from apps.dynamic_forms.models import DynamicFormResponse

    if key is None:
        return
    match = Q(limit_key=key)
    if key.startswith("member:") and principal.member is not None:
        # A submission made before one_per_account was enabled has no member limit key.
        match |= Q(member=principal.member)
    existing = DynamicFormResponse.objects.filter(match, form=form, status=ResponseStatus.SUBMITTED)
    if exclude is not None:
        existing = existing.exclude(pk=exclude.pk)
    found = existing.first()
    if found is None:
        return
    extra = {"response_id": str(found.pk)} if owns(found, form, principal) else {}
    raise conflict("already_submitted", ALREADY_SUBMITTED_DETAIL, extra=extra)


def consume_or_refuse(plan, *, form, version, principal) -> None:
    """Spend every proof of ``plan``; a proof that is invalid, expired or already used is ``verification_required``."""
    errors = consume_claims(plan.claims, form=form, version=version, principal=principal)
    if errors:
        raise answers_error("verification_required", errors)


def _source_fields(placement) -> dict:
    return {
        "source_kind": placement.kind,
        "source_page": placement.page,
        "source_block_id": placement.block_id,
        "source_sort_order": placement.sort_order,
        "source_route": placement.route[:ROUTE_MAX_LENGTH],
        "source_title": (placement.title or "")[:TITLE_MAX_LENGTH],
    }


def _edit_until(settings: dict, member, now):
    if member is None or settings.get("allow_response_editing") is not True:
        return None
    return now + timedelta(hours=int(settings.get("edit_window_hours") or 1))


def save_new(response, *, update_fields=None) -> None:
    """Save ``response`` in a savepoint: a unique constraint lost to a concurrent request is a 409."""
    try:
        with transaction.atomic():
            response.save(update_fields=update_fields)
    except IntegrityError:
        raise submission_conflict() from None


def _create(ctx, plan, *, placement, submission_key, key):
    from apps.dynamic_forms.models import DynamicForm, DynamicFormResponse

    form, principal = ctx.form, ctx.principal
    member = principal.member if links_member(form, principal) else None
    document = build_answers_snapshot(ctx.items, plan.values, plan.extras)
    number = form.next_number
    DynamicForm.objects.filter(pk=form.pk).update(next_number=F("next_number") + 1)
    response = DynamicFormResponse(
        form=form,
        version=ctx.version,
        status=ResponseStatus.SUBMITTED,
        number=number,
        submitted_at=ctx.now,
        member_ref=member.pk if member is not None else None,
        respondent_label=respondent_label(document, linked_member=member),
        answers=document,
        submission_key=submission_key,
        limit_key=key,
        edit_until=_edit_until(ctx.settings, member, ctx.now),
        **_source_fields(placement),
        **owner_fields(form, principal),
    )
    save_new(response)
    attach_uploads(plan.uploads, response)
    if member is not None:
        DynamicFormResponse.objects.filter(form=form, member=member, status=ResponseStatus.DRAFT).delete()
    return response


def submit_response(request, slug, data: dict) -> tuple[dict, int]:
    """``(body, status)``: 201 for a new response, 200 for an idempotent replay. ``data`` is the validated body
    (``version_id``, ``submission_key``, ``source``, ``answers``)."""
    form = find_form(slug)
    principal = principal_for_request(request)
    with transaction.atomic():
        form = lock_form(form)
        replay = _replay(form, principal, data["submission_key"])
        if replay is not None:
            return result_body(form, replay), 200
        require_open(form)
        require_access(form, principal)
        version = require_version(form, data["version_id"])
        require_supported(form, version)
        placement = resolve_placement(form, data["source"])
        if placement is None:
            raise invalid_request(PLACEMENT_DETAIL)
        ctx = AnswerContext(
            form=form,
            version=version,
            items=version_items(version),
            settings=version_settings(version),
            principal=principal,
            now=timezone.now(),
        )
        plan = validate_answers(ctx, data["answers"])
        consume_or_refuse(plan, form=form, version=version, principal=principal)
        member = principal.member if links_member(form, principal) else None
        key = limit_key(ctx.settings, member=member, values=plan.values)
        check_limit(form, key, principal)
        response = _create(ctx, plan, placement=placement, submission_key=data["submission_key"], key=key)
        return result_body(form, response), 201
