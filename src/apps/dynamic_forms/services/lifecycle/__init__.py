"""Form lifecycle: drafts, versions, publishing and scheduling, duplication, import/export and the audit trail.

``validate_live_access`` lives here (the package already holds eight modules): changing who may respond to a
published form must keep its live version valid. ``access_mode`` is not versioned, so a change applies to the
PUBLISHED version at once; the schema validators re-run on that version under the new mode, and only problems the
new mode introduces are reported (a validator that became stricter since publishing never blocks a change).
"""

from .audit import record
from .drafts import DraftInvalidError, create_form, register_new_form, save_draft, validate_draft_payload
from .duplicate import duplicate_form
from .errors import FormImportError, LifecycleError, StaleDraftError
from .portable import export_form, import_form
from .rules import form_is_referenced, set_slug, slug_is_locked
from .status import FormAvailability, count_submitted, effective_status
from .transitions import archive, close, publish, reopen, schedule, unarchive

__all__ = [
    "DraftInvalidError",
    "FormAvailability",
    "FormImportError",
    "LifecycleError",
    "StaleDraftError",
    "archive",
    "close",
    "count_submitted",
    "create_form",
    "duplicate_form",
    "effective_status",
    "export_form",
    "form_is_referenced",
    "import_form",
    "publish",
    "record",
    "register_new_form",
    "reopen",
    "save_draft",
    "schedule",
    "set_slug",
    "slug_is_locked",
    "unarchive",
    "validate_draft_payload",
    "validate_live_access",
]

_LIVE_ACCESS_SUFFIX = "Publish a version without them before changing the access mode."


def _problems(items, settings, mode) -> list[str]:
    from apps.dynamic_forms.services.schema import SchemaError, validate_items, validate_settings

    problems: list[str] = []
    try:
        items = validate_items(items, access_mode=mode)
    except SchemaError as exc:
        problems += [message for messages in exc.errors.values() for message in messages]
    try:
        validate_settings(settings, items=items, access_mode=mode)
    except SchemaError as exc:
        problems += [message for messages in exc.errors.values() for message in messages]
    return list(dict.fromkeys(problems))


def validate_live_access(form, *, access_mode=None) -> None:
    """Raise ``LifecycleError`` (code ``live_access``, errors keyed ``access_mode``) when the published version of
    ``form`` cannot run under ``access_mode`` (default: ``form.access_mode``, e.g. an unsaved admin change)."""
    from apps.dynamic_forms.models import DynamicForm, DynamicFormVersion

    if form.pk is None or form.published_version_id is None:
        return
    version = DynamicFormVersion.objects.filter(pk=form.published_version_id).values("schema", "settings").first()
    if version is None:
        return
    items = (version["schema"] or {}).get("items") or []
    settings = version["settings"] or {}
    stored_mode = DynamicForm.objects.filter(pk=form.pk).values_list("access_mode", flat=True).first()
    new_mode = access_mode or form.access_mode
    known = set(_problems(items, settings, stored_mode)) if stored_mode and stored_mode != new_mode else set()
    introduced = [problem for problem in _problems(items, settings, new_mode) if problem not in known]
    if introduced:
        message = f"The published version cannot run with this access. {' '.join(introduced)} {_LIVE_ACCESS_SUFFIX}"
        raise LifecycleError(message, code="live_access", errors={"access_mode": [message]})
