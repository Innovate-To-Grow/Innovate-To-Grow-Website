"""Compute approval inputs without persisting a copy of private values or expanding rollback permissions."""

from collections import defaultdict

from .snapshots import DeleteRows


def _values(obj):
    return [field.value_from_object(obj) for field in obj._meta.concrete_fields]


def _relations(model, ids, *, lock):
    """Changing a many-to-many membership need not touch the parent timestamp (or its save hooks)."""
    for field in model._meta.many_to_many:
        through = field.remote_field.through
        qs = through._base_manager.filter(**{field.m2m_field_name() + "__in": ids}).order_by("pk")
        if lock:
            qs = qs.select_for_update()
        yield (model._meta.label, field.name, list(qs.values_list()))


def review_rows(rows, *, lock):
    """Include protected dependencies in memory. Recheck each group under lock before applying a decision."""
    deleting = isinstance(rows, DeleteRows)
    if deleting:
        rows = [*rows, *rows.review_only]
    groups = defaultdict(dict)
    for row in rows:
        groups[type(row)][row.pk] = row
    state = []
    for model in sorted(groups, key=lambda m: m._meta.label):
        group = groups[model]
        if lock:
            # Related rows may have changed since an inline, an action or the deletion collector read them.
            # Lock only the underlying table. Joined Admin querysets can contain nullable relationships.
            current = model._base_manager.select_for_update().filter(pk__in=group).order_by("pk")
            if len(current) != len(group) or any(_values(row) != _values(group[row.pk]) for row in current):
                return {"stale_cascade": True} if deleting else {"stale_rows": True}
        state.extend((model._meta.label, _values(group[pk])) for pk in sorted(group, key=str))
        state.extend(_relations(model, list(group), lock=lock))
    return state
