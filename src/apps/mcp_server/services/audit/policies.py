"""Per-model rules of the audit trail: rows it never snapshots or restores, fields it never compares, rows it turns
off instead of deleting, caches it clears after a rollback, and calls it can only partly undo.

A rollback saves rows back raw (``post_save`` with ``raw=True``), so receivers that skip raw saves do not run. Sending
``post_save`` again as a normal save is not safe (a creation receiver may send an email), so the few receivers whose
work a rollback must redo are listed here as hooks instead.
"""

from django.core.cache import cache
from django.db import transaction

from apps.core.services.db_tools.safe_orm.constants import DENIED_MODEL_NAME_PARTS

# Fields a background job rewrites after the call (the Amplify edge sync of a redirect): not a later edit.
SYSTEM_FIELDS = {
    "cms.routeredirect": frozenset(
        {"edge_sync_status", "edge_sync_error", "edge_sync_attempted_at", "edge_synced_at", "edge_rule_managed"}
    ),
}
# Rows that cannot be deleted (``RouteRedirect.delete`` raises): a rollback switches them off instead.
DEACTIVATE_ON_REMOVE = frozenset({"cms.routeredirect"})

LEFT_OUT_NOTE = "Rows holding sign-in credentials or MCP-only data ({labels}) went with this delete; a rollback "
LEFT_OUT_NOTE += "recreates everything else but never them."
REGISTRATION_NOTE = (
    "Event registrations changed: a rollback restores the rows but does not re-sync the event's registration Google "
    "Sheet; run its sheet sync in I2G Admin afterwards."
)
REGISTRATION_LABEL = "event.eventregistration"


def is_restorable(model) -> bool:
    """Whether the audit trail may snapshot and write back rows of ``model``: never the apps the MCP tools never reach
    (its own grants and audit trail, auth, sessions: ``bridge.exposure``) nor a credential by name (the
    safe_orm name rule: tokens, credentials, sessions, permissions, configs).

    safe_orm's explicit label list is not used: it also names rows the dedicated CMS tools own (pages, blocks) and
    plain cascade children (helpdesk tickets, mail state), which a rollback must bring back."""
    from ..tools.admin.bridge.exposure import MCP_DENIED_APP_LABELS, MCP_DENIED_MODEL_LABELS

    opts = model._meta
    if opts.app_label in MCP_DENIED_APP_LABELS or opts.label_lower in MCP_DENIED_MODEL_LABELS:
        return False
    return not any(part in opts.model_name for part in DENIED_MODEL_NAME_PARTS)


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
