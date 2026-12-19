"""Row snapshots for rollback: Django serializer records (``{"model", "pk", "fields"}``, many-to-many included).

A snapshot is the full row, so a rollback can save it back exactly. ``rows_for_delete`` collects every row a delete
would remove (cascades included) in an order that can be recreated parents first, then the rows it would only change
(``on_delete=SET_NULL`` / ``SET_DEFAULT``). Such a row's record carries ``SET_BY_DELETE``: the values the delete gives
it, i.e. what the call left. Rows of models the audit trail never restores (``policies.is_restorable``) are left out.
"""

import json

from django.core import serializers
from django.core.serializers.json import DjangoJSONEncoder
from django.db import DEFAULT_DB_ALIAS, models, router
from django.db.models.deletion import Collector

from .policies import is_restorable

# A delete or admin action touching more rows than this is not snapshotted row by row: it is irreversible.
MAX_SNAPSHOT_ROWS = 500
SET_BY_DELETE = "set_by_delete"


class SnapshotTooLargeError(Exception):
    pass


def serialize_rows(rows) -> list[dict]:
    rows = [row for row in (rows or []) if row is not None and row.pk is not None]
    if len(rows) > MAX_SNAPSHOT_ROWS:
        raise SnapshotTooLargeError(f"{len(rows)} rows is more than a rollback snapshot keeps ({MAX_SNAPSHOT_ROWS}).")
    records = serializers.serialize("python", rows)
    for row, record in zip(rows, records, strict=True):
        if getattr(row, "_mcp_set_by_delete", None):
            record[SET_BY_DELETE] = row._mcp_set_by_delete
    return json.loads(json.dumps(records, cls=DjangoJSONEncoder))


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


def children_of(obj: models.Model, child_models) -> list[models.Model]:
    """Rows of ``child_models`` that point at ``obj`` through a foreign key (an admin's inline children)."""
    rows = []
    for child_model in child_models:
        for field in child_model._meta.fields:
            if isinstance(field, models.ForeignKey) and isinstance(obj, field.related_model):
                rows.extend(child_model._default_manager.filter(**{field.name: obj.pk})[: MAX_SNAPSHOT_ROWS + 1])
    return rows


class DeleteRows(list):
    """``rows_for_delete``'s rows, with ``left_out``: the labels of the rows it did not keep."""

    left_out: list[str]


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
    it only changes. Rows ``policies.is_restorable`` refuses (credentials, MCP-only data) are listed in ``left_out``
    instead, unless they are ``objs`` themselves."""
    objs = list(objs)
    result = DeleteRows()
    result.left_out = []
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
    targets = {_key(obj) for obj in objs}
    for row in rows:
        if _key(row) in targets or is_restorable(type(row)):
            result.append(row)
        else:
            result.left_out.append(row._meta.label_lower)
    return result
