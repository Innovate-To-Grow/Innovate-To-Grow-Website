"""Undo one MCP call: put every row it changed back the way it was, as the Admin who asks for it.

Rollback reads the call's ``McpChange`` snapshots, newest first. Unless forced, it first looks for later edits to
those rows (``conflicts``) and changes nothing when it finds any. Then, in one transaction, it deletes the rows the
call created (children first) and saves every ``before`` record back (parents first, many-to-many included: from the
row's own list on an update, from the snapshotted link rows on a delete, never both); see ``restorer``. Rows the call
snapshotted but left as they were are neither checked nor written: a later edit to them stays. A redirect the call
created is switched off instead of deleted (redirects cannot be deleted). Rows the audit trail never restores
(credentials, MCP-only data, rows only their own admin pages change) are refused, and a restored row that points at a
row gone since the call stops the rollback. The security fields (``policies.security_fields``) are never written,
forced or not: an existing row keeps its own, a recreated row gets them closed. Each row it touches needs the same
I2G Admin permission a person would need to make that edit by hand, and each leaves a history line ("Rolled back MCP
call …"), so a rollback is audited like any other admin edit.
"""

from django.apps import apps
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.core.utils.access import user_is_admin
from apps.mcp_server.models import McpCallLog

from .conflicts import RollbackError, find_conflicts
from .policies import run_after_rollback
from .restorer import Restorer

__all__ = ["RollbackError", "open_changes", "rollback_call"]


def _refusal(call) -> str:
    if call.rolled_back_at is not None:
        return "This call was already rolled back."
    if call.status != McpCallLog.Status.SUCCESS:
        return "Only a call that succeeded changed anything to roll back."
    if call.reversibility == McpCallLog.Reversibility.NONE:
        return "This call changed nothing in the database."
    return "This call cannot be undone (its effects outside the database cannot be taken back)."


def _check_links(labels) -> None:
    """Foreign keys are checked at commit; check them now, so a restored row pointing at a row deleted since the call
    is refused like any other misfit instead of failing the commit."""
    tables = [apps.get_model(label)._meta.db_table for label in sorted(labels)]
    try:
        connection.check_constraints(table_names=tables)
    except IntegrityError as exc:
        raise RollbackError(f"A restored row points at a row deleted since the call: {exc}") from exc


def open_changes(call) -> list:
    return list(reversed(list(call.changes.filter(rolled_back_at__isnull=True).order_by("created_at"))))


def rollback_call(call, *, actor, force: bool = False) -> dict:
    """Roll back ``call`` as ``actor``.

    Returns ``{"restored": [...], "conflicts": [...], "rolled_back": bool}``: ``restored`` lists only the rows it
    wrote. With conflicts and no ``force`` nothing changes and ``rolled_back`` is False. Raises ``RollbackError`` when
    the call cannot or may not be rolled back; nothing is changed then either.
    """
    if not user_is_admin(actor):
        raise RollbackError("Only an Admin can roll back an MCP call.")
    with transaction.atomic():
        locked = McpCallLog.objects.select_for_update().get(pk=call.pk)
        if not locked.can_roll_back:
            raise RollbackError(_refusal(locked))
        changes = open_changes(locked)
        conflicts = find_conflicts(changes)
        if conflicts and not force:
            return {"restored": [], "conflicts": conflicts, "rolled_back": False}
        restorer = Restorer(locked, actor)
        for change in changes:
            restorer.apply(change)
        _check_links(restorer.touched)
        run_after_rollback(restorer.touched)
        now = timezone.now()
        locked.changes.filter(pk__in=[change.pk for change in changes]).update(rolled_back_at=now)
        McpCallLog.objects.filter(pk=locked.pk).update(rolled_back_at=now, rolled_back_by=actor, updated_at=now)
    call.rolled_back_at, call.rolled_back_by = now, actor
    return {"restored": restorer.restored, "conflicts": conflicts, "rolled_back": True}
