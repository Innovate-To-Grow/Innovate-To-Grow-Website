"""Publish, schedule, close, reopen, archive and unarchive a form. Every transition locks the form row and writes an
audit event.

Publishing validates the draft and snapshots it into an immutable ``DynamicFormVersion``; when neither the questions
nor the settings changed since the published version, that version is kept (no new number). A form that was closed
stays closed when new changes are published: only an explicit reopen (or a new schedule) accepts responses again.
Scheduling is publishing with ``opens_at`` in the future (there is no separate stored state).
"""

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from ...constants import LAYOUT_TYPES, AuditAction, LifecycleState
from .audit import record
from .drafts import DraftInvalidError, draft_items, validate_draft_payload
from .errors import LifecycleError, StaleDraftError
from .rules import form_field_errors, schema_digest

_UNSET = object()


def _lock(form):
    from apps.dynamic_forms.models import DynamicForm

    return DynamicForm.objects.select_for_update().get(pk=form.pk)


def _finish(form, locked):
    form.refresh_from_db()
    return locked


def _check_publishable(locked, now):
    errors = form_field_errors(locked, check_published=False)
    if locked.closes_at and locked.closes_at <= now:
        errors.setdefault("closes_at", []).append("The closing time has passed. Move or clear it before publishing.")
    if errors:
        raise LifecycleError("Fix the form settings before publishing.", code="invalid_form", errors=errors)


def _next_version(locked, items, settings, actor, now):
    from apps.dynamic_forms.models import DynamicFormVersion

    # The title and description are versioned with the questions: saving them changes only the draft.
    schema = {"items": items, "title": locked.title, "description": locked.description}
    digest = schema_digest(schema)
    current = locked.published_version
    if current is not None and current.schema_digest == digest and current.settings == settings:
        return current, False
    number = (DynamicFormVersion.objects.filter(form=locked).aggregate(top=Max("number"))["top"] or 0) + 1
    version = DynamicFormVersion.objects.create(
        form=locked,
        number=number,
        schema=schema,
        settings=settings,
        schema_digest=digest,
        published_by=actor,
        published_at=now,
    )
    return version, True


def publish(form, actor, *, expected_revision):
    """Publish the current draft and return the published ``DynamicFormVersion``.

    ``expected_revision`` is the draft revision the admin reviewed (``None`` skips the check, for scripts). Raises
    ``StaleDraftError``, ``DraftInvalidError`` (questions/settings) or ``LifecycleError`` (state or form fields).
    """
    with transaction.atomic():
        locked = _lock(form)
        if expected_revision is not None and expected_revision != locked.draft_revision:
            raise StaleDraftError(locked.draft_revision)
        if locked.lifecycle_state == LifecycleState.ARCHIVED:
            raise LifecycleError("This form is archived. Unarchive it before publishing.", code="archived")
        now = timezone.now()
        _check_publishable(locked, now)
        items, settings = validate_draft_payload(locked, items=draft_items(locked), settings=locked.draft_settings)
        if not any(item.get("type") not in LAYOUT_TYPES for item in items):
            raise DraftInvalidError({"__all__": ["Add at least one question before publishing."]}, scope="items")
        version, created = _next_version(locked, items, settings, actor, now)
        fields = ["published_version", "updated_by", "updated_at"]
        locked.published_version = version
        locked.updated_by = actor
        if locked.lifecycle_state == LifecycleState.DRAFT:
            locked.lifecycle_state = LifecycleState.PUBLISHED
            fields.append("lifecycle_state")
        if locked.first_published_at is None:
            locked.first_published_at = now
            fields.append("first_published_at")
        locked.save(update_fields=fields)
        scheduled = bool(locked.opens_at and locked.opens_at > now)
        record(
            AuditAction.FORM_SCHEDULED if scheduled else AuditAction.FORM_PUBLISHED,
            actor=actor,
            form=locked,
            target_ref=version.pk,
            details={"version": version.number, "new_version": created, "state": locked.lifecycle_state},
        )
    form.refresh_from_db()
    return version


def schedule(form, actor, *, opens_at, closes_at=_UNSET, expected_revision):
    """Set the opening (and optionally the closing) time, then publish. ``opens_at`` must be in the future.

    Scheduling states when the form opens, so a manually closed form is reopened (audited) to open at that time."""
    if opens_at is None or opens_at <= timezone.now():
        raise LifecycleError("Choose an opening time in the future.", code="invalid_schedule")
    with transaction.atomic():
        locked = _lock(form)
        locked.opens_at = opens_at
        fields = ["opens_at", "updated_at"]
        if closes_at is not _UNSET:
            locked.closes_at = closes_at
            fields.append("closes_at")
        if locked.closes_at and locked.closes_at <= opens_at:
            raise LifecycleError(
                "The closing time must be after the opening time.",
                code="invalid_schedule",
                errors={"closes_at": ["The closing time must be after the opening time."]},
            )
        reopened = locked.lifecycle_state == LifecycleState.CLOSED
        if reopened:
            locked.lifecycle_state, locked.closed_at = LifecycleState.PUBLISHED, None
            fields += ["lifecycle_state", "closed_at"]
        locked.save(update_fields=fields)
        if reopened:
            record(AuditAction.FORM_REOPENED, actor=actor, form=locked, details={"scheduled": True})
        return publish(form, actor, expected_revision=expected_revision)


def close(form, actor):
    """Stop accepting responses now (manual close)."""
    with transaction.atomic():
        locked = _lock(form)
        if locked.lifecycle_state != LifecycleState.PUBLISHED or locked.published_version_id is None:
            raise LifecycleError("Only a published form that is not closed can be closed.", code="not_published")
        locked.lifecycle_state = LifecycleState.CLOSED
        locked.closed_at = timezone.now()
        locked.updated_by = actor
        locked.save(update_fields=["lifecycle_state", "closed_at", "updated_by", "updated_at"])
        record(AuditAction.FORM_CLOSED, actor=actor, form=locked)
    return _finish(form, locked)


def reopen(form, actor):
    """Accept responses again after a manual close. Refused while the closing time has passed."""
    with transaction.atomic():
        locked = _lock(form)
        if locked.lifecycle_state != LifecycleState.CLOSED:
            raise LifecycleError("Only a closed form can be reopened.", code="not_closed")
        if locked.closes_at and locked.closes_at <= timezone.now():
            raise LifecycleError(
                "The closing time has passed. Move or clear the closing time before reopening the form.",
                code="deadline_passed",
                errors={"closes_at": ["The closing time has passed."]},
            )
        locked.lifecycle_state = LifecycleState.PUBLISHED
        locked.closed_at = None
        locked.updated_by = actor
        locked.save(update_fields=["lifecycle_state", "closed_at", "updated_by", "updated_at"])
        record(AuditAction.FORM_REOPENED, actor=actor, form=locked)
    return _finish(form, locked)


def archive(form, actor):
    """Hide the form everywhere (respondents see it as unavailable). Responses and files are kept."""
    with transaction.atomic():
        locked = _lock(form)
        if locked.lifecycle_state == LifecycleState.ARCHIVED:
            raise LifecycleError("This form is already archived.", code="archived")
        previous = locked.lifecycle_state
        locked.lifecycle_state = LifecycleState.ARCHIVED
        locked.archived_at = timezone.now()
        locked.updated_by = actor
        locked.save(update_fields=["lifecycle_state", "archived_at", "updated_by", "updated_at"])
        record(AuditAction.FORM_ARCHIVED, actor=actor, form=locked, details={"previous_state": previous})
    return _finish(form, locked)


def unarchive(form, actor):
    """Restore an archived form: closed when it was ever published (reopen it explicitly), otherwise a draft."""
    with transaction.atomic():
        locked = _lock(form)
        if locked.lifecycle_state != LifecycleState.ARCHIVED:
            raise LifecycleError("Only an archived form can be unarchived.", code="not_archived")
        published = locked.published_version_id is not None
        locked.lifecycle_state = LifecycleState.CLOSED if published else LifecycleState.DRAFT
        locked.archived_at = None
        fields = ["lifecycle_state", "archived_at", "updated_by", "updated_at"]
        if published and locked.closed_at is None:
            locked.closed_at = timezone.now()
            fields.append("closed_at")
        locked.updated_by = actor
        locked.save(update_fields=fields)
        record(AuditAction.FORM_UNARCHIVED, actor=actor, form=locked, details={"state": locked.lifecycle_state})
    return _finish(form, locked)
