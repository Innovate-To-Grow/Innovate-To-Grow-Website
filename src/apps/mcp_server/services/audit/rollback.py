"""Undo one MCP call: put every row it changed back the way it was, as the Admin who asks for it.

Rollback reads the call's ``McpChange`` snapshots, newest first. Unless forced, it first looks for later edits to
those rows (``conflicts``) and changes nothing when it finds any. Then, in one transaction, it deletes the rows the
call created (children first) and saves every ``before`` record back (parents first, many-to-many included: from the
row's own list on an update, from the snapshotted link rows on a delete, never both). A redirect the call created is
switched off instead of deleted (redirects cannot be deleted). Rows the audit trail never restores (credentials,
MCP-only data, rows only their own admin pages change) are refused, and a restored row that points at a row gone
since the call stops the rollback. The security fields (``policies.security_fields``) are never written, forced or
not: an existing row keeps its own, a recreated row gets them closed. Each row it touches needs the same I2G Admin
permission a person would need to make that edit by hand, and each leaves a history line ("Rolled back MCP call …"),
so a rollback is audited like any other admin edit.
"""

from django.apps import apps
from django.contrib import admin
from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.core import serializers
from django.core.serializers.base import DeserializationError
from django.db import IntegrityError, connection, models, transaction
from django.db.models import ProtectedError
from django.http import HttpRequest
from django.utils import timezone

from apps.core.utils.access import user_is_admin
from apps.mcp_server.models import McpCallLog

from .conflicts import RollbackError, changed_fields, current_row, find_conflicts, record_key
from .policies import DEACTIVATE_ON_REMOVE, closed_value, deactivate, is_restorable, run_after_rollback, security_fields

__all__ = ["RollbackError", "open_changes", "rollback_call"]


def _permission_request(actor) -> HttpRequest:
    request = HttpRequest()
    request.method = "POST"
    request.user = actor
    return request


def write_back(deserialized, record, *, existing: bool, save_m2m: bool) -> None:
    """Save one ``before`` record raw without its security fields: an existing row gets only the record's other
    fields written (it keeps its current password, status, flags and permissions); a recreated row gets them closed.
    A record taken before snapshots left these fields out still never writes them."""
    obj = deserialized.object
    model = type(obj)
    secured = security_fields(model)
    if existing:
        saved = record.get("fields", {})
        names = [f.name for f in model._meta.concrete_fields if f.name in saved and f.name not in secured]
        if names:
            models.Model.save_base(obj, raw=True, update_fields=names)
    else:
        for field in model._meta.concrete_fields:
            if field.name in secured:
                setattr(obj, field.attname, closed_value(field))
        models.Model.save_base(obj, raw=True)
    if save_m2m:
        for name, values in (deserialized.m2m_data or {}).items():
            if name not in secured:
                getattr(obj, name).set(values)


class _Restorer:
    """Applies one call's changes as ``actor``, recording what it did for the result and the history."""

    def __init__(self, call, actor):
        self.actor, self.request = actor, _permission_request(actor)
        self.message = f"Rolled back MCP call {call.pk} ({call.tool})"
        self.restored = []
        self.touched = set()

    def _require(self, model, permission: str, obj=None) -> None:
        model_admin = admin.site._registry.get(model)
        if model_admin is None:
            return
        checks = {
            "add": lambda: model_admin.has_add_permission(self.request),
            "change": lambda: model_admin.has_change_permission(self.request, obj),
            "delete": lambda: model_admin.has_delete_permission(self.request, obj),
        }
        if not checks[permission]():
            raise RollbackError(f"I2G Admin does not allow you to {permission} this {model._meta.verbose_name}.")

    def _log(self, obj, flag) -> None:
        if obj._meta.auto_created:
            return  # a many-to-many link row: its parent's history covers it, and it has no admin page
        LogEntry.objects.log_actions(
            user_id=self.actor.pk, queryset=[obj], action_flag=flag, change_message=self.message, single_object=True
        )

    def _note(self, action: str, obj) -> None:
        self.touched.add(obj._meta.label_lower)
        self.restored.append(
            {"action": action, "model": obj._meta.label_lower, "pk": str(obj.pk), "object": str(obj)[:200]}
        )

    def remove(self, record) -> None:
        """Delete a row the call created (it may already be gone: removed with its parent, or later)."""
        row = current_row(record)
        if row is None:
            return
        if record["model"] in DEACTIVATE_ON_REMOVE:
            self._require(type(row), "change", row)
            deactivate(row)
            self._log(row, CHANGE)
            self._note("deactivated", row)
            return
        self._require(type(row), "delete", row)
        self._log(row, DELETION)
        self._note("removed", row)
        try:
            row.delete()
        except ProtectedError as exc:
            raise RollbackError(f"{row._meta.verbose_name} {row} is still in use: {exc.args[0]}") from exc

    def restore(self, deserialized, record, *, save_m2m: bool) -> None:
        """Save one ``before`` record back: recreate it if it is gone, else overwrite it."""
        obj = deserialized.object
        existing = type(obj)._default_manager.filter(pk=obj.pk).first()
        if not is_restorable(type(obj)):
            if existing is not None and not changed_fields(record, existing):
                return  # unchanged: nothing to write
            raise RollbackError(f"A rollback never writes {obj._meta.verbose_name} rows (credentials or MCP data).")
        if existing is None:
            self._require(type(obj), "add")
        else:
            self._require(type(obj), "change", existing)
        write_back(deserialized, record, existing=existing is not None, save_m2m=save_m2m)
        self._log(obj, ADDITION if existing is None else CHANGE)
        self._note("recreated" if existing is None else "restored", obj)

    def apply(self, change) -> None:
        before_keys = {record_key(record) for record in change.before}
        for record in reversed(change.after):
            if record_key(record) not in before_keys:
                self.remove(record)
        # A delete snapshot holds the link rows of every many-to-many it removed (both sides): restoring the row's
        # own list as well would insert each link twice.
        save_m2m = change.operation != "delete"
        try:
            records = serializers.deserialize("python", change.before)
            for deserialized, record in zip(records, change.before, strict=True):
                self.restore(deserialized, record, save_m2m=save_m2m)
        except (DeserializationError, IntegrityError) as exc:
            raise RollbackError(f"A saved row no longer fits the database: {exc}") from exc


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

    Returns ``{"restored": [...], "conflicts": [...], "rolled_back": bool}``. With conflicts and no ``force``
    nothing changes and ``rolled_back`` is False. Raises ``RollbackError`` when the call cannot or may not be rolled
    back; nothing is changed then either.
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
        restorer = _Restorer(locked, actor)
        for change in changes:
            restorer.apply(change)
        _check_links(restorer.touched)
        run_after_rollback(restorer.touched)
        now = timezone.now()
        locked.changes.filter(pk__in=[change.pk for change in changes]).update(rolled_back_at=now)
        McpCallLog.objects.filter(pk=locked.pk).update(rolled_back_at=now, rolled_back_by=actor, updated_at=now)
    call.rolled_back_at, call.rolled_back_by = now, actor
    return {"restored": restorer.restored, "conflicts": conflicts, "rolled_back": True}
