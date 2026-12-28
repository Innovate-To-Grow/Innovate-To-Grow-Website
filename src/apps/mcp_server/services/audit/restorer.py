"""Writing one rollback: deleting what a call created and saving its ``before`` records back, as the Admin who asks.

Only rows the call changed are written: a row it snapshotted but left as it was (``conflicts.unchanged_keys``, e.g.
the other blocks of a page whose one block it edited) keeps whatever it holds now, so a later edit to it stays. A
change whose rows were written also moves its main object's ``auto_now`` timestamps to now (a page's ``updated_at``):
the rollback is a new edit, so a read taken before it no longer passes a write's ``expected_updated_at``.
"""

from django.apps import apps
from django.contrib import admin
from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.core import serializers
from django.core.exceptions import ValidationError
from django.core.serializers.base import DeserializationError
from django.db import IntegrityError, models
from django.db.models import ProtectedError
from django.http import HttpRequest
from django.utils import timezone

from apps.cms.models import CMSBlock
from apps.cms.services.pages.sponsors.wall_locks import guard_wall_write

from .conflicts import RollbackError, changed_fields, current_row, record_key, unchanged_keys
from .policies import DEACTIVATE_ON_REMOVE, closed_value, deactivate, is_restorable, security_fields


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


class Restorer:
    """Applies one call's changes as ``actor``, recording what it did for the result and the history."""

    def __init__(self, call, actor):
        self.actor, self.request = actor, _permission_request(actor)
        self.message = f"Rolled back MCP call {call.pk} ({call.tool})"
        self.restored = []
        self.touched = set()
        self.logged = set()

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
        self.logged.add((obj._meta.label_lower, str(obj.pk)))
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
        if isinstance(obj, CMSBlock):
            # JSON sponsor picks are invisible to the foreign key checks at the end of rollback.
            guard_wall_write([obj], require_existing=True)
        write_back(deserialized, record, existing=existing is not None, save_m2m=save_m2m)
        self._log(obj, ADDITION if existing is None else CHANGE)
        self._note("recreated" if existing is None else "restored", obj)

    def apply(self, change) -> None:
        unchanged = unchanged_keys(change)
        written = len(self.restored)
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
                if record_key(record) not in unchanged:
                    self.restore(deserialized, record, save_m2m=save_m2m)
        except ValidationError as exc:
            raise RollbackError(" ".join(exc.messages)) from exc
        except (DeserializationError, IntegrityError) as exc:
            raise RollbackError(f"A saved row no longer fits the database: {exc}") from exc
        if len(self.restored) > written:
            self._touch_main(change)

    def _touch_main(self, change) -> None:
        """Move the main object's ``auto_now`` timestamps to now, and note the rollback in its history when only the
        rows around it (a page's blocks) were written."""
        try:
            model = apps.get_model(change.model_label)
            stamps = [field.attname for field in model._meta.concrete_fields if getattr(field, "auto_now", False)]
            row = model._default_manager.filter(pk=change.object_pk).first() if change.object_pk and stamps else None
        except (LookupError, ValueError, ValidationError):
            return  # an action's change has no main object; a model or pk that no longer fits has nothing to touch
        if row is None:
            return
        now = timezone.now()
        model._default_manager.filter(pk=row.pk).update(**dict.fromkeys(stamps, now))
        if (row._meta.label_lower, str(row.pk)) not in self.logged:
            self._log(row, CHANGE)
