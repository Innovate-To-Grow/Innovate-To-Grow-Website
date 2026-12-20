"""Per-model rules of the audit trail: rows and fields it never snapshots or writes back, fields it never compares,
rows it turns off instead of deleting, caches it clears after a rollback, and calls it can only partly undo.

A rollback saves rows back raw (``post_save`` with ``raw=True``), so receivers that skip raw saves do not run, and
nothing a model's own ``save`` or a ModelAdmin guards runs either. So a rollback never writes what only those guards
may change: rows a credential or a protected admin page owns (``is_restorable``) and, on every other row, the sign-in
secrets, account state, verified flags and permission flags (``security_fields``). Both rules apply to the snapshots
(never stored) and to the restore (never written, even from an older snapshot that holds them, and also when the
rollback is forced). An existing row keeps its current values for them; a row the rollback recreates gets them closed
(``closed_value``: no usable password, inactive, unverified, no permission).

Sending ``post_save`` again as a normal save is not safe (a creation receiver may send an email), so the few receivers
whose work a rollback must redo are listed here as hooks instead.
"""

import functools
import re

from django.apps import apps
from django.conf import settings
from django.contrib.auth.hashers import is_password_usable, make_password
from django.core.cache import cache
from django.db import models, transaction

from apps.core.services.db_tools.safe_orm import is_model_denied
from apps.core.services.db_tools.safe_orm.constants import (
    DENIED_FIELD_NAMES,
    DENIED_WRITE_MODEL_LABELS,
    SENSITIVE_FIELD_RE,
)

# Fields a background job rewrites after the call (the Amplify edge sync of a redirect): not a later edit.
SYSTEM_FIELDS = {
    "cms.routeredirect": frozenset(
        {"edge_sync_status", "edge_sync_error", "edge_sync_attempted_at", "edge_synced_at", "edge_rule_managed"}
    ),
}
# Rows that cannot be deleted (``RouteRedirect.delete`` raises): a rollback switches them off instead.
DEACTIVATE_ON_REMOVE = frozenset({"cms.routeredirect"})
# A sign-in credential no safe_orm list names: the one-time handoff from an admin session to the legacy viewer.
NEVER_RESTORED = frozenset({"core.legacyaccessgrant"})
# Names the secret pattern matches that hold no secret and that MCP tools write: the site's CSS design tokens.
NOT_SECRET = {"cms.sitesettings": frozenset({"design_tokens"})}
VERIFIED_RE = re.compile(r"(^|_)verified(_at)?$")
# The user model's sign-in and account state: only the Members admin changes it (activation, sign-in, passwords).
ACCOUNT_FIELDS = frozenset({"password", "last_login", "is_active", "registration_pending"})

LEFT_OUT_NOTE = "Rows a rollback never writes back (sign-in credentials, MCP data or rows only their own admin pages "
LEFT_OUT_NOTE += "change: {labels}) went with this delete; a rollback recreates everything else but never them."
WITHHELD_NOTE = (
    "A rollback never writes back passwords, account status, verified flags, permissions or rows only their own admin "
    "pages change, and a row it recreates gets them closed (no password, inactive, unverified). This call changed "
    "some of them, so a rollback leaves them as they are: {items}."
)
REGISTRATION_NOTE = (
    "Event registrations changed: a rollback restores the rows but does not re-sync the event's registration Google "
    "Sheet; run its sheet sync in I2G Admin afterwards."
)
REGISTRATION_LABEL = "event.eventregistration"


@functools.cache
def is_restorable(model) -> bool:
    """Whether the audit trail may snapshot and write back rows of ``model``.

    Never the apps and models the MCP tools never reach (its own grants and audit trail, auth, sessions:
    ``bridge.exposure``), nor what safe_orm denies reading (dynamic forms, step-up grants, staged member imports, the
    helpdesk, mail and delivery state, credentials by name) or writing as rows (sign-in contacts, verification
    challenges, invitations, the RSA key, background jobs), nor ``NEVER_RESTORED``. The rows the dedicated CMS tools
    write (pages, blocks) are the exception: safe_orm denies them to the generic tools only. A many-to-many link row
    is restorable when both rows it links are."""
    from ..tools.admin.bridge.exposure import DEDICATED_TOOLS, MCP_DENIED_APP_LABELS, MCP_DENIED_MODEL_LABELS

    opts = model._meta
    if opts.label_lower in DEDICATED_TOOLS:
        return True
    if opts.auto_created:
        return all(is_restorable(field.related_model) for field in opts.fields if field.is_relation)
    if opts.app_label in MCP_DENIED_APP_LABELS:
        return False
    if opts.label_lower in MCP_DENIED_MODEL_LABELS | DENIED_WRITE_MODEL_LABELS | NEVER_RESTORED:
        return False
    return not is_model_denied(model, write=False)


def _is_user_model(model) -> bool:
    return model._meta.label_lower == settings.AUTH_USER_MODEL.lower()


def _is_security_field(model, field) -> bool:
    names = {field.name, getattr(field, "attname", None) or field.name}
    if any(name in DENIED_FIELD_NAMES or SENSITIVE_FIELD_RE.search(name) for name in names):
        return True
    return bool(VERIFIED_RE.search(field.name)) or (_is_user_model(model) and field.name in ACCOUNT_FIELDS)


@functools.cache
def security_fields(model) -> frozenset:
    """The fields of ``model`` a rollback never snapshots nor writes back: safe_orm's denied and secret-looking names
    (passwords, hashes, tokens, staff and superuser flags, groups and permissions), verified flags, the user model's
    sign-in and account state, and a many-to-many whose link rows are not restorable."""
    opts = model._meta
    exempt = NOT_SECRET.get(opts.label_lower, frozenset())
    found = set()
    for field in [*opts.concrete_fields, *opts.many_to_many]:
        if field.primary_key or field.name in exempt:
            continue
        if _is_security_field(model, field):
            found.add(field.name)
        elif field.many_to_many and not is_restorable(field.remote_field.through):
            found.add(field.name)
    return frozenset(found)


def closed_value(field):
    """What a recreated row gets for a security field: no usable password, False, else the field's default."""
    if field.name == "password" and _is_user_model(field.model):
        return make_password(None)
    if isinstance(field, models.BooleanField):
        return False
    return field.get_default()


def _is_closed(field, value) -> bool:
    if field.name == "password" and _is_user_model(field.model):
        return not value or not is_password_usable(value)
    if field.many_to_many:
        return not value
    if isinstance(field, models.BooleanField):
        return value is False
    return value == field.get_default()


def _changed(label: str, restorable: bool, old, new) -> str | None:
    """How ``lost_on_rollback`` names one row's withheld change, or None when a rollback undoes it all."""
    if old is None:  # the call created the row: a rollback removes it unless it is never written
        return None if restorable else label
    if not restorable:
        return label
    model = apps.get_model(label)
    if new is None:  # the call removed the row: a rollback recreates it with these closed
        names = [name for name, value in old.items() if not _is_closed(model._meta.get_field(name), value)]
    else:
        names = [name for name in old if _comparable(old[name]) != _comparable(new.get(name))]
    return f"{label} ({', '.join(sorted(names))})" if names else None


def _comparable(value):
    return sorted(str(item) for item in value) if isinstance(value, list) else value


def lost_on_rollback(before: dict, after: dict) -> list[str]:
    """What a rollback cannot put back, from ``snapshots.withheld`` before and after a write: rows it never writes
    that the call created, changed or removed, and security fields the call changed (or that a recreated row would
    get closed). Labels and field names only, never values."""
    lost = set()
    for key in before.keys() | after.keys():
        old, new = before.get(key), after.get(key)
        restorable = (old or new)[0]
        if old is not None and new is not None and old[1] == new[1]:
            continue
        found = _changed(key[0], restorable, old and old[1], new and new[1])
        if found:
            lost.add(found)
    return sorted(lost)


def system_fields(model) -> frozenset:
    return SYSTEM_FIELDS.get(model._meta.label_lower, frozenset())


def deactivate(row) -> None:
    row.is_active = False
    row.save()


def _clear_current_projects() -> None:
    from apps.event.services.current_projects import CURRENT_PROJECTS_CACHE_KEY

    cache.delete(CURRENT_PROJECTS_CACHE_KEY)


# What a raw restore skips that the rollback must redo, by model (``event.signals.current_project_changed`` and
# ``schedule_changed``). Each hook runs once per rollback, after the commit.
AFTER_ROLLBACK = {
    "event.currentproject": _clear_current_projects,
    "event.currentprojectschedule": _clear_current_projects,
}


def run_after_rollback(labels) -> None:
    hooks = {AFTER_ROLLBACK[label] for label in labels if label in AFTER_ROLLBACK}
    for hook in hooks:
        transaction.on_commit(hook)


def rollback_notes(rows) -> list[str]:
    """Why a rollback of a write snapshotting ``rows`` cannot undo all of it (each note makes the call partial)."""
    notes = []
    left_out = sorted(set(getattr(rows, "left_out", ())))
    if left_out:
        notes.append(LEFT_OUT_NOTE.format(labels=", ".join(left_out)))
    if any(row is not None and row._meta.label_lower == REGISTRATION_LABEL for row in rows or ()):
        notes.append(REGISTRATION_NOTE)
    return notes
