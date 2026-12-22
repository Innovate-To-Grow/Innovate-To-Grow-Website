"""Row snapshots for rollback: Django serializer records (``{"model", "pk", "fields"}``, many-to-many included).

A snapshot is the row as a rollback may write it back: every field except the security fields
(``policies.security_fields``), and only rows of models the audit trail restores (``policies.is_restorable``).
``withheld`` is what snapshots leave out, kept in memory during the call (never stored) so the call can say what a
rollback would not undo (``lost_on_rollback``). ``rows_for_delete`` collects every row a delete would remove (cascades included) in an order
that can be recreated parents first, then the rows it would only change (``on_delete=SET_NULL`` / ``SET_DEFAULT``).
Such a row's record carries ``SET_BY_DELETE``: the values the delete gives it, i.e. what the call left.
"""

import json

from django.apps import apps
from django.core import serializers
from django.core.serializers.json import DjangoJSONEncoder
from django.db import DEFAULT_DB_ALIAS, models, router
from django.db.models.deletion import Collector

from .policies import is_closed, is_restorable, security_fields

# A delete or admin action touching more rows than this is not snapshotted row by row: it is irreversible.
MAX_SNAPSHOT_ROWS = 500
SET_BY_DELETE = "set_by_delete"


class SnapshotTooLargeError(Exception):
    pass


def _saved(rows) -> list[models.Model]:
    return [row for row in (rows or []) if row is not None and row.pk is not None]


def _records(rows) -> list[dict]:
    """JSON-safe serializer records of ``rows`` without their security fields."""
    records = serializers.serialize("python", rows)
    for row, record in zip(rows, records, strict=True):
        secured = security_fields(type(row))
        record["fields"] = {name: value for name, value in record["fields"].items() if name not in secured}
        marks = getattr(row, "_mcp_set_by_delete", None)
        if marks:
            record[SET_BY_DELETE] = {name: value for name, value in marks.items() if name not in secured}
    return json.loads(json.dumps(records, cls=DjangoJSONEncoder))


def serialize_rows(rows) -> list[dict]:
    """Snapshot records of the restorable ones among ``rows`` (security fields left out)."""
    rows = [row for row in _saved(rows) if is_restorable(type(row))]
    if len(rows) > MAX_SNAPSHOT_ROWS:
        raise SnapshotTooLargeError(f"{len(rows)} rows is more than a rollback snapshot keeps ({MAX_SNAPSHOT_ROWS}).")
    return _records(rows)


def row_fields(row) -> dict:
    """``row``'s fields as a snapshot holds them (security fields left out), whatever its model: for comparisons."""
    return _records([row])[0]["fields"]


def withheld(rows) -> dict:
    """What snapshots of ``rows`` leave out, by ``(label, pk)``: ``(False, fields)`` for a row a rollback never
    writes, ``(True, security fields)`` for the others that have any. In memory only: never stored or shown, only
    compared (``lost_on_rollback``)."""
    found = {}
    for row in _saved(rows):
        model = type(row)
        restorable = is_restorable(model)
        names = security_fields(model) if restorable else None
        if restorable and not names:
            continue
        fields = serializers.serialize("python", [row])[0]["fields"]
        found[_key(row)] = (restorable, fields if names is None else {name: fields.get(name) for name in names})
    return found


def comparable(value):
    """A snapshot value as compared: many-to-many values are pk lists whose order follows the related model's
    ordering, not the change."""
    return sorted(str(item) for item in value) if isinstance(value, list) else value


def _changed(label: str, restorable: bool, old, new) -> str | None:
    """How ``lost_on_rollback`` names one row's withheld change, or None when a rollback undoes it all."""
    if old is None:  # the call created the row: a rollback removes it unless it is never written
        return None if restorable else label
    if not restorable:
        return label
    model = apps.get_model(label)
    if new is None:  # the call removed the row: a rollback recreates it with these closed
        names = [name for name, value in old.items() if not is_closed(model._meta.get_field(name), value)]
    else:
        names = [name for name in old if comparable(old[name]) != comparable(new.get(name))]
    return f"{label} ({', '.join(sorted(names))})" if names else None


def lost_on_rollback(before: dict, after: dict) -> list[str]:
    """What a rollback cannot put back, from ``withheld`` before and after a write: rows it never writes that the
    call created, changed or removed, and security fields the call changed (or that a recreated row would get
    closed). Labels and field names only, never values."""
    lost = set()
    for key in before.keys() | after.keys():
        old, new = before.get(key), after.get(key)
        if old is not None and new is not None and old[1] == new[1]:
            continue
        found = _changed(key[0], (old or new)[0], old and old[1], new and new[1])
        if found:
            lost.add(found)
    return sorted(lost)


def reload_rows(rows) -> list[models.Model]:
    """Fresh copies of ``rows`` from the database (what a write left), skipping any that are gone."""
    fresh = []
    for row in rows or []:
        if row is None or row.pk is None:
            continue
        found = type(row)._default_manager.filter(pk=row.pk).first()
        if found is not None:
            fresh.append(found)
    return fresh


def children_of(obj: models.Model, child_models, *, complete=()) -> list[models.Model]:
    """Rows of ``child_models`` that point at ``obj`` through a foreign key (an admin's inline children)."""
    rows = []
    for child_model in child_models:
        for field in child_model._meta.fields:
            if isinstance(field, models.ForeignKey) and isinstance(obj, field.related_model):
                related = child_model._default_manager.filter(**{field.name: obj.pk})
                # The rollback size limit may never truncate a review of editable inline content.
                rows.extend(related if child_model in complete else related[: MAX_SNAPSHOT_ROWS + 1])
    return rows


class DeleteRows(list):
    """``rows_for_delete``'s rows, with ``left_out``: the labels of the rows it did not keep."""

    left_out: list[str]
    # Only for computing the in-memory approval revision. Never serialized for rollback.
    review_only: list[models.Model]


def _key(row) -> tuple[str, str]:
    return row._meta.label_lower, str(row.pk)


def _updated_rows(collector, deleted: set) -> list[models.Model]:
    """The rows the delete changes without removing them, each marked with the values it gets."""
    rows = {}
    for (field, value), batches in collector.field_updates.items():
        for batch in batches:
            for row in batch[: MAX_SNAPSHOT_ROWS + 1]:  # a queryset or a list of instances
                if _key(row) in deleted:
                    continue
                row = rows.setdefault(_key(row), row)
                marks = getattr(row, "_mcp_set_by_delete", None) or {}
                marks[field.name] = value.pk if isinstance(value, models.Model) else value
                row._mcp_set_by_delete = marks
    return list(rows.values())


def rows_for_delete(objs) -> DeleteRows:
    """Every row deleting ``objs`` removes, ordered so recreating them in this order puts parents first, then the rows
    it only changes. Rows ``policies.is_restorable`` refuses (credentials, MCP-only data, rows only their own admin
    pages change) are listed in ``left_out`` instead, ``objs`` themselves included."""
    objs = list(objs)
    result = DeleteRows()
    result.left_out = []
    result.review_only = []
    if not objs:
        return result
    using = router.db_for_write(type(objs[0]), instance=objs[0]) or DEFAULT_DB_ALIAS
    collector = Collector(using=using)
    collector.collect(objs)
    collector.sort()
    # Fast-deleted rows (children with no signals or cascades of their own) go first: the reversal below puts
    # them after every parent the collector holds.
    rows = []
    for queryset in collector.fast_deletes:
        rows.extend(queryset[: MAX_SNAPSHOT_ROWS + 1])
    for _model, instances in collector.data.items():
        rows.extend(instances)
    # The collector orders deletion children first; recreation runs the other way.
    rows = list(reversed(rows)) + _updated_rows(collector, {_key(row) for row in rows})
    if len(rows) > MAX_SNAPSHOT_ROWS:
        raise SnapshotTooLargeError(f"Deleting this removes {len(rows)} rows, more than a rollback keeps.")
    for row in rows:
        if is_restorable(type(row)):
            result.append(row)
        else:
            result.left_out.append(row._meta.label_lower)
            result.review_only.append(row)
    return result
