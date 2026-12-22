"""Has anything changed a call's rows since the call? Rolling back over a later edit would silently undo it.

A call's ``after`` snapshot is what it left. If a row it left is gone, or its saved values differ now (timestamps
that every save rewrites aside), someone or something edited it later; a row the call deleted that exists again was
recreated later. A row the call only changed by deleting another (``SET_NULL``) is judged by the values the delete
gave it. Removing a row the call created must not take later rows with it (``cascades``). Each is a conflict: the
rollback stops and shows them unless the Admin chooses to overwrite. A row the call snapshotted but left as it was
(``unchanged_keys``) is not the call's edit: it is neither checked nor written back, so a later edit to it stays.
Conflicts name fields, never values, so a conflict list is safe to show whatever the row holds.
"""

from django.apps import apps
from django.db import models

from .policies import security_fields, system_fields
from .snapshots import SET_BY_DELETE, comparable, row_fields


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


def differing_fields(model, current: dict, saved: dict) -> list[str]:
    """The fields whose values differ between two snapshots of a ``model`` row (timestamps, and the security fields a
    rollback never writes, ignored)."""
    ignored = _auto_timestamp_fields(model) | system_fields(model) | security_fields(model)
    names = (set(current) | set(saved)) - ignored
    return sorted(name for name in names if comparable(current.get(name)) != comparable(saved.get(name)))


def changed_fields(record, row) -> list[str]:
    """The fields whose stored value differs from the snapshot ``record`` (see ``differing_fields``)."""
    return differing_fields(type(row), row_fields(row), record.get("fields", {}))


def unchanged_keys(change) -> set[tuple[str, str]]:
    """The rows ``change`` snapshotted but left as they were: a block write snapshots the whole page, because an
    insert renumbers every block, yet changes one block. Their ``before`` and ``after`` hold the same values (the
    timestamps a re-save rewrites aside), so a rollback neither checks nor writes them: a later edit to one of them is
    not the call's, is no conflict, and stays."""
    after = {record_key(record): record for record in change.after}
    same = set()
    for record in change.before:
        key = record_key(record)
        left = after.get(key)
        if left is None or SET_BY_DELETE in record:
            continue
        if not differing_fields(model_for(record), left.get("fields", {}), record.get("fields", {})):
            same.add(key)
    return same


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
    """Conflicts across ``changes`` (newest first). A row a newer change of the same call changed is judged by that
    newer change only: the older snapshot of it is expected to differ. A row a change left as it was
    (``unchanged_keys``) is judged by the change that did change it, if any; if none did, only a removal that would
    reach it (``cascades``) makes it a conflict."""
    from .cascades import removal_conflicts

    conflicts, seen = [], set()
    for change in changes:
        unchanged = unchanged_keys(change)
        after = after_records(change)
        after_keys = {record_key(record) for record in after}
        for record in after:
            if record_key(record) in seen or record_key(record) in unchanged:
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
        seen |= (after_keys | {record_key(record) for record in change.before}) - unchanged
    return conflicts + removal_conflicts(changes, seen)
