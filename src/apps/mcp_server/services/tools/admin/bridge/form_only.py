"""Admin form fields that are not model fields, and which of them an AI may set.

A field an admin form declares beyond the model's columns is an instruction to that admin, not data: what it does
is up to ``clean``/``save_model`` (``EventRegistrationAdminForm.send_ticket_email`` queues an email). The generic
write tools run at write access (only the destructive changes in ``writes.gates`` wait for an Admin's approval) and
are logged as fully reversible, so such a field is refused unless it is listed below as one that only edits stored
data. Listing is opt-in on purpose: a name-based
denylist (``send_*``, ``notify*``) would let the next side-effect field through under a name nobody guessed.

A listed field is reviewed by hand, so the secret-name heuristic (``is_name_denied``) does not apply to it: the
Site Settings fields are named ``token__colors__primary`` and hold CSS values, not credentials.

A listed field that does reach outside the database gets a note: setting it marks the call as only partly
reversible (``ctx.note_side_effect``). None does today.
"""

from fnmatch import fnmatchcase

from django.core.exceptions import FieldDoesNotExist
from django.db import models

from ...core import ToolError
from .exposure import exposed_actions
from .fields import is_name_denied

# model label (lower case) → {form field name pattern: side-effect note ("" when it only edits stored data)}.
ALLOWED_FORM_ONLY = {
    # One field per design token (and a "reset group" box), folded back into SiteSettings.design_tokens in clean().
    "cms.sitesettings": {"token__*": "", "reset__*": ""},
    # The ticket-type audience pickers and the plain/HTML switch, stored in the campaign's own columns on save.
    "mail.emailcampaign": {"ticket": "", "exclude_ticket": "", "body_format": ""},
    "mail.smscampaign": {"ticket": "", "exclude_ticket": ""},
}


def is_model_field(model, name: str) -> bool:
    try:
        return isinstance(model._meta.get_field(name), models.Field)
    except FieldDoesNotExist:
        return False


def _entry(model, name: str):
    """The allowlist note for a form-only ``name`` (``""`` when harmless), or ``None`` when it is not allowed."""
    for pattern, note in ALLOWED_FORM_ONLY.get(model._meta.label_lower, {}).items():
        if fnmatchcase(name, pattern):
            return note
    return None


def is_listed(model, name: str) -> bool:
    """Whether ``name`` is a form-only field on the list above."""
    return not is_model_field(model, name) and _entry(model, name) is not None


def is_form_only_refused(model, name: str) -> bool:
    """Whether ``name`` is a form-only field the generic write tools refuse."""
    return not is_model_field(model, name) and _entry(model, name) is None


def is_hidden(model, name: str, *, write: bool = False) -> bool:
    """``is_name_denied``, except for a listed form-only field."""
    return is_name_denied(model, name, write=write) and not is_listed(model, name)


def is_settable(model, name: str, *, write: bool = True) -> bool:
    """Whether an AI may see (``write=False``) or give a value for admin form field ``name``."""
    return not is_hidden(model, name, write=write) and not is_form_only_refused(model, name)


def check_form_only(model, model_admin, request, name: str) -> None:
    """ToolError for a refused form-only field, pointing at the admin actions (full access, approved) instead."""
    if not is_form_only_refused(model, name):
        return
    actions = [action for action in exposed_actions(model_admin, request) if action != "delete_selected"]
    hint = (
        f" To do what it does, use run_admin_action with one of: {', '.join(actions)} (full access, once an Admin "
        "approved it)."
        if actions
        else " Do it in I2G Admin."
    )
    raise ToolError(
        f"'{name}' is an option of the admin form, not a stored field: saving with it can do more than change the "
        f"record (send an email, for example), so it cannot be set over MCP.{hint}"
    )


def note_side_effects(ctx, model, names) -> None:
    """Mark the call partly reversible for every submitted allowed field that reaches outside the database."""
    for name in names:
        note = None if is_model_field(model, name) else _entry(model, name)
        if note:
            ctx.note_side_effect(note)
