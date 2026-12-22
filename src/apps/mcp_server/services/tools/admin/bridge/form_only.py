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
from .fields import is_name_denied

# model label (lower case) → {form field name pattern: side-effect note ("" when it only edits stored data)}.
ALLOWED_FORM_ONLY = {
    # One field per design token (and a "reset group" box), folded back into SiteSettings.design_tokens in clean().
    "cms.sitesettings": {"token__*": "", "reset__*": ""},
    # The ticket-type audience pickers and the plain/HTML switch, stored in the campaign's own columns on save.
    "mail.emailcampaign": {"ticket": "", "exclude_ticket": "", "body_format": ""},
    "mail.smscampaign": {"ticket": "", "exclude_ticket": ""},
}
# model label (lower case) → {refused form-only field: what does the same over MCP}, named in its refusal.
DONE_OVER_MCP = {
    "event.eventregistration": {
        "send_ticket_email": (
            "To email the ticket, save the registration without it, then use get_ticket_email_status and "
            "send_ticket_emails (full access with ticket emails enabled)."
        ),
    },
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


def check_form_only(model, name: str) -> None:
    """ToolError for a refused form-only field. No admin action does what such a field does, so the refusal names no
    action: it names the dedicated tool that does (``DONE_OVER_MCP``: a registration's send_ticket_email, D-3), or
    else sends the user to the form in I2G Admin."""
    if not is_form_only_refused(model, name):
        return
    refused = (
        f"'{name}' is an option of the admin form, not a stored field: saving with it can do more than change the "
        "record (send an email, for example), so it cannot be set over MCP"
    )
    instead = DONE_OVER_MCP.get(model._meta.label_lower, {}).get(name)
    if instead:
        raise ToolError(f"{refused}. {instead}")
    raise ToolError(
        f"{refused}, and no MCP tool does what it does. Leave it out; if its effect is needed, ask the user to save the "
        "record with it in I2G Admin."
    )


def note_side_effects(ctx, model, names) -> None:
    """Mark the call partly reversible for every submitted allowed field that reaches outside the database."""
    for name in names:
        note = None if is_model_field(model, name) else _entry(model, name)
        if note:
            ctx.note_side_effect(note)
