"""Has anything changed a call's rows since the call? Rolling back over a later edit would silently undo it.

A call's ``after`` snapshot is what it left. If a row it left is gone, or its saved values differ now (timestamps
that every save rewrites aside), someone or something edited it later; a row the call deleted that exists again was
recreated later. A row the call only changed by deleting another (``SET_NULL``) is judged by the values the delete
gave it. Removing a row the call created must not take later rows with it (``cascades``). Each is a conflict: the rollback stops and shows them unless the Admin chooses to overwrite.
Conflicts name fields, never values, so a conflict list is safe to show whatever the row holds.
"""

from django.apps import apps
from django.db import models

from .policies import security_fields, system_fields
from .snapshots import SET_BY_DELETE, row_fields


class RollbackError(Exception):
    """The call cannot be rolled back (not reversible, already rolled back, not allowed, data no longer fits)."""


def record_key(record) -> tuple[str, str]:
    return record["model"], str(record["pk"])


def model_for(record) -> type[models.Model]:
    try:
        return apps.get_model(record["model"])
    except (LookupError, ValueError) as exc:
        raise RollbackError(f"{record['model']} no longer exists, so this call cannot be rolled back.") from exc


def current_row(record):
    return model_for(record)._default_manager.filter(pk=record["pk"]).first()


def _auto_timestamp_fields(model) -> set[str]:
    """Fields every save rewrites (``updated_at``): a difference there alone is not a later edit."""
    names = set()
    for field in model._meta.concrete_fields:
        if getattr(field, "auto_now", False) or getattr(field, "auto_now_add", False):
            names.add(field.name)
    return names


def _comparable(value):
    # Many-to-many values are pk lists whose order follows the related model's ordering, not the change.
    if isinstance(value, list):
        return sorted(str(item) for item in value)
    return value


def changed_fields(record, row) -> list[str]:
    """The fields whose stored value differs from the snapshot ``record`` (timestamps, and the security fields a
    rollback never writes, ignored)."""
    current = row_fields(row)
    saved = record.get("fields", {})
    ignored = _auto_timestamp_fields(type(row)) | system_fields(type(row)) | security_fields(type(row))
    names = (set(current) | set(saved)) - ignored
    return sorted(name for name in names if _comparable(current.get(name)) != _comparable(saved.get(name)))


def conflict_entry(change, record, reason: str, fields=()) -> dict:
    return {
        "change": str(change.pk),
        "model": record["model"],
        "pk": str(record["pk"]),
        "object": change.object_repr if str(record["pk"]) == change.object_pk else "",
        "reason": reason,
        "fields": list(fields),
    }


def _after_conflict(change, record):
    row = current_row(record)
    if row is None:
        return conflict_entry(change, record, "deleted since the call")
    fields = changed_fields(record, row)
    if fields:
        return conflict_entry(change, record, "changed since the call", fields)
    return None


def left_by_delete(record) -> dict:
    """What a delete left of a row it only changed: the ``before`` record with the values the delete gave it."""
    return {**record, "fields": {**record.get("fields", {}), **record[SET_BY_DELETE]}}


def after_records(change) -> list[dict]:
    """What ``change`` left: its ``after`` snapshot plus the rows its delete only changed."""
    after_keys = {record_key(record) for record in change.after}
    kept = [left_by_delete(r) for r in change.before if SET_BY_DELETE in r and record_key(r) not in after_keys]
    return [*change.after, *kept]


def find_conflicts(changes) -> list[dict]:
    """Conflicts across ``changes`` (newest first). A row a newer change of the same call touched is judged by that
    newer change only: the older snapshot of it is expected to differ."""
    from .cascades import removal_conflicts

    conflicts, seen = [], set()
    for change in changes:
        after = after_records(change)
        after_keys = {record_key(record) for record in after}
        for record in after:
            if record_key(record) in seen:
                continue
            conflict = _after_conflict(change, record)
            if conflict:
                conflicts.append(conflict)
        for record in change.before:
            key = record_key(record)
            if key in after_keys or key in seen:
                continue
            if current_row(record) is not None:
                conflicts.append(conflict_entry(change, record, "recreated since the call deleted it"))
        seen |= after_keys | {record_key(record) for record in change.before}
    return conflicts + removal_conflicts(changes, seen)
