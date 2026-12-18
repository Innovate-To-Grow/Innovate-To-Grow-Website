"""Create forms and save their drafts.

A draft save is optimistic: the editor sends the ``draft_revision`` it loaded, the row is locked, and a mismatch raises
``StaleDraftError`` instead of silently replacing a newer save. Saving a draft never touches ``published_version``,
so respondents keep seeing the published version until the next explicit publish.
"""

from django.db import transaction

from ...access import grant_all
from ...constants import AuditAction, LifecycleState
from .audit import record
from .errors import LifecycleError, StaleDraftError
from .rules import published_items


class DraftInvalidError(LifecycleError):
    """The draft's questions (``scope="items"``, keys = item ids) or settings (``scope="settings"``, keys = setting
    names) are invalid. ``"__all__"`` holds form-wide messages."""

    def __init__(self, errors: dict[str, list[str]], *, scope: str):
        super().__init__("Fix the highlighted problems and try again.", code="invalid_draft", errors=errors)
        self.scope = scope


def validate_draft_payload(form, *, items, settings, access_mode=None) -> tuple[list[dict], dict]:
    """Normalized (items, settings) for ``form``; raises ``DraftInvalidError``. Item ids are checked against every
    published version of the form, so a retired id is never reused for an incompatible question."""
    from apps.dynamic_forms.services.schema import SchemaError, validate_items, validate_settings

    previous = published_items(form) if form.pk else []
    mode = access_mode or form.access_mode
    try:
        normalized = validate_items(
            items if items is not None else [], access_mode=mode, previous_items=previous or None
        )
    except SchemaError as exc:
        raise DraftInvalidError(exc.errors, scope="items") from exc
    try:
        normalized_settings = validate_settings(
            settings if settings is not None else {}, items=normalized, access_mode=mode
        )
    except SchemaError as exc:
        raise DraftInvalidError(exc.errors, scope="settings") from exc
    return normalized, normalized_settings


def draft_items(form):
    schema = form.draft_schema if isinstance(form.draft_schema, dict) else {}
    return schema.get("items", [])


def register_new_form(form, actor, *, action=AuditAction.FORM_CREATED, details=None):
    """Bookkeeping for a form just created by ``actor`` (admin add view, ``create_form``, import): ownership, every
    capability for the creator, and one audit row (``action``)."""
    changed = []
    for field in ("owner", "created_by", "updated_by"):
        if actor is not None and getattr(form, f"{field}_id") is None:
            setattr(form, field, actor)
            changed.append(field)
    if changed:
        form.save(update_fields=[*changed, "updated_at"])
    if actor is not None and getattr(actor, "pk", None) is not None:
        grant_all(form, actor, granted_by=actor)
    record(action, actor=actor, form=form, details={"slug": form.slug, **(details or {})})
    return form


def create_form(*, actor, slug, title, **fields):
    """Create a draft form owned by ``actor`` (validated like the admin form) and give the creator every capability."""
    from apps.dynamic_forms.models import DynamicForm

    with transaction.atomic():
        form = DynamicForm(slug=slug, title=title, **fields)
        form.full_clean()
        form.save()
        register_new_form(form, actor)
    return form


def save_draft(form, *, items, settings, expected_revision, actor, access_mode=None):
    """Validate and store the draft, bump ``draft_revision`` and return the refreshed form.

    ``access_mode`` validates against an access mode that is being saved together with the draft (the admin form);
    it defaults to the stored one.
    """
    from apps.dynamic_forms.models import DynamicForm

    with transaction.atomic():
        locked = DynamicForm.objects.select_for_update().get(pk=form.pk)
        if expected_revision != locked.draft_revision:
            raise StaleDraftError(locked.draft_revision)
        if locked.lifecycle_state == LifecycleState.ARCHIVED:
            raise LifecycleError("This form is archived. Unarchive it before editing.", code="archived")
        normalized, normalized_settings = validate_draft_payload(
            locked, items=items, settings=settings, access_mode=access_mode
        )
        locked.draft_schema = {"items": normalized}
        locked.draft_settings = normalized_settings
        locked.draft_revision += 1
        locked.updated_by = actor
        locked.save(update_fields=["draft_schema", "draft_settings", "draft_revision", "updated_by", "updated_at"])
        details = {"revision": locked.draft_revision, "items": len(normalized)}
        record(AuditAction.FORM_UPDATED, actor=actor, form=locked, details=details)
    form.refresh_from_db()
    return form
