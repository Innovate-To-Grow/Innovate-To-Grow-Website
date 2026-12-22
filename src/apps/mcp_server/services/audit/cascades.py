"""What removing a row the call created would also do: a later row that points at it is deleted with it (cascade),
loses its link (``SET_NULL``), or keeps it from being removed at all (``PROTECT``). So is a row the call snapshotted
but left as it was and someone linked to the created row since: the rollback neither checks nor restores that row
(``conflicts.unchanged_keys``). A rollback must not take such a row with it silently, so each one is a conflict."""

from django.db import DEFAULT_DB_ALIAS, router
from django.db.models import ProtectedError, RestrictedError
from django.db.models.deletion import Collector

from .conflicts import conflict_entry, current_row, record_key
from .policies import DEACTIVATE_ON_REMOVE
from .snapshots import MAX_SNAPSHOT_ROWS

DELETED_WITH = "added or linked since the call; removing a row the call created would delete it"
UNLINKED = "added or linked since the call; removing a row the call created would clear its link"
BLOCKS = "added or linked since the call; it uses a row the call created, which then cannot be removed"


def _record(row) -> dict:
    return {"model": row._meta.label_lower, "pk": str(row.pk)}


def _rows(batch):
    return batch[:MAX_SNAPSHOT_ROWS]  # a queryset or a list of instances


def _collected(row) -> list[tuple[object, str, list[str]]]:
    """``(row, reason, fields)`` for every row that removing ``row`` would delete, change or be blocked by."""
    collector = Collector(using=router.db_for_write(type(row), instance=row) or DEFAULT_DB_ALIAS)
    try:
        collector.collect([row])
    except (ProtectedError, RestrictedError) as exc:
        return [(blocker, BLOCKS, []) for blocker in exc.args[1]]
    found = [(other, DELETED_WITH, []) for instances in collector.data.values() for other in instances]
    found += [(other, DELETED_WITH, []) for batch in collector.fast_deletes for other in _rows(batch)]
    for (field, _value), batches in collector.field_updates.items():
        found += [(other, UNLINKED, [field.name]) for batch in batches for other in _rows(batch)]
    return found


def removal_conflicts(changes, known: set) -> list[dict]:
    """Conflicts for the rows outside ``known`` (every row the call created, changed or deleted) that the rollback's
    removals reach."""
    conflicts, reported = [], set()
    for change in changes:
        before_keys = {record_key(record) for record in change.before}
        for record in change.after:
            if record_key(record) in before_keys or record["model"] in DEACTIVATE_ON_REMOVE:
                continue
            row = current_row(record)
            if row is None:
                continue
            for other, reason, fields in _collected(row):
                key = record_key(_record(other))
                if key in known or key in reported:
                    continue
                reported.add(key)
                conflicts.append(conflict_entry(change, _record(other), reason, fields))
    return conflicts
