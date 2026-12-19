"""The builder page's form: the form's own fields, the draft settings fields and the posted question list.

Validation of the draft happens here, under the form row's lock (the admin's change view runs in one transaction),
so a failed save re-renders the page with everything the admin typed: questions (the posted ``draft_schema``),
settings and errors keyed by question id for the builder. A draft that changed since the editor loaded it
(``draft_revision``) is refused with ``STALE_MESSAGE`` instead of silently replacing the newer save. The revision covers
the form's own fields too: saving any of them bumps it, and every save that writes something checks it.
"""

from django import forms

from ...models import DynamicForm
from ...services.lifecycle import DraftInvalidError, LifecycleError, validate_draft_payload, validate_live_access
from .draft_fields import (
    DraftSettingsFields,
    error_field,
    initial_from_settings,
    limit_field_choices,
    parse_schema,
    settings_from_cleaned,
    stored_items,
)
from .forms import DomainsField, ModelErrorsMixin

STALE_MESSAGE = (
    "Someone else saved this form after you opened it. Your edits are still here; review them and save again."
)
QUESTIONS_MESSAGE = "Some questions need attention. Open the Questions tab to fix them."
ACCESS_NEEDS_EDITOR = (
    "The draft has questions or settings that need Login Required or Restricted access. Someone who can edit the "
    "questions has to change them before the access can change."
)

CHANGE_FIELDS = (
    "title",
    "slug",
    "description",
    "access_mode",
    "allowed_email_domains",
    "allow_standalone_page",
    "opens_at",
    "closes_at",
    "max_responses",
    "closed_message",
)


class DynamicFormChangeForm(ModelErrorsMixin, forms.ModelForm, DraftSettingsFields):
    """``can_edit`` (set per request by the admin) enables the draft: questions and settings fields."""

    can_edit = False
    allowed_email_domains = DomainsField()

    class Meta:
        model = DynamicForm
        fields = CHANGE_FIELDS

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.builder_errors: dict[str, list[str]] = {}
        self.draft_update = None
        self.stale = False
        self.current_revision = self.instance.draft_revision
        for name, value in initial_from_settings(self.instance.draft_settings).items():
            self.initial.setdefault(name, value)
        if "limit_field_id" in self.fields:
            items = stored_items(self.instance)
            if self.is_bound:
                items = parse_schema(self.data.get("draft_schema"))[0] or items
            self.fields["limit_field_id"].choices = limit_field_choices(items)

    def clean(self):
        cleaned = super().clean()
        self._check_live_access(cleaned)
        if self.can_edit:
            self._clean_draft(cleaned)
        elif "access_mode" in self.fields and cleaned.get("access_mode", self.instance.access_mode) != (
            self.instance.access_mode
        ):
            self._check_stored_draft(cleaned["access_mode"])
        self._check_revision()
        return cleaned

    def form_changes(self) -> list[str]:
        """The form's own fields this save writes (``changed_data`` compares with the row loaded for this request)."""
        return [name for name in self.changed_data if name in CHANGE_FIELDS]

    def _check_revision(self):
        """Any save that writes something (the form's own fields or the draft) must start from the current revision:
        both bump it, so a page opened before someone else's save is refused instead of silently undoing it."""
        if self.draft_update is None and not self.form_changes():
            return
        locked = DynamicForm.objects.select_for_update().get(pk=self.instance.pk)
        self.current_revision = locked.draft_revision
        if _revision(self.data.get("draft_revision")) != locked.draft_revision:
            self.stale = True
            self.draft_update = None
            self.add_error(None, STALE_MESSAGE)

    def _check_live_access(self, cleaned):
        """A new access mode must still suit the PUBLISHED version (it applies to it at once)."""
        mode = cleaned.get("access_mode")
        if "access_mode" not in self.fields or not mode or mode == self.instance.access_mode:
            return
        try:
            validate_live_access(self.instance, access_mode=mode)
        except LifecycleError as exc:
            for message in exc.errors.get("access_mode") or [exc.message]:
                self.add_error("access_mode", message)

    def _clean_draft(self, cleaned):
        items, problem = parse_schema(self.data.get("draft_schema"))
        if problem:
            self.builder_errors["__all__"] = [problem]
            self.add_error(None, problem)
            return
        locked = DynamicForm.objects.select_for_update().get(pk=self.instance.pk)
        self.current_revision = locked.draft_revision
        mode = cleaned.get("access_mode") or self.instance.access_mode
        try:
            normalized = validate_draft_payload(
                locked, items=items, settings=settings_from_cleaned(cleaned), access_mode=mode
            )
        except DraftInvalidError as exc:
            self._report(exc, cleaned)
            return
        if normalized in ((stored_items(locked), locked.draft_settings), _normalized_stored(locked, mode)):
            return
        self.draft_update = {"items": normalized[0], "settings": normalized[1], "revision": locked.draft_revision}

    def _report(self, exc, cleaned):
        if exc.scope == "items":
            self.builder_errors.update(exc.errors)
            self.add_error(None, QUESTIONS_MESSAGE)
            return
        for key, messages in exc.errors.items():
            field = error_field(key, cleaned)
            if field in self._errors:
                continue  # The field refused its own input; the validator only saw it missing.
            for message in messages:
                self.add_error(field if field in self.fields else None, message)

    def _check_stored_draft(self, new_mode):
        """A user who cannot edit the questions changes the access mode: the stored draft must stay valid."""
        items, settings = stored_items(self.instance), self.instance.draft_settings
        try:
            validate_draft_payload(self.instance, items=items, settings=settings)
        except DraftInvalidError:
            return  # Already invalid under the current mode: the access change is not what breaks it.
        try:
            validate_draft_payload(self.instance, items=items, settings=settings, access_mode=new_mode)
        except DraftInvalidError:
            self.add_error("access_mode", ACCESS_NEEDS_EDITOR)


def _normalized_stored(form, mode):
    """The stored draft as a save would store it (None when it is not valid as stored), so a page saved without
    changes does not count as a new draft revision."""
    try:
        return validate_draft_payload(form, items=stored_items(form), settings=form.draft_settings, access_mode=mode)
    except DraftInvalidError:
        return None


def _revision(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None
