from collections import defaultdict
from typing import Any

from django.db import models, router
from django.db.models.deletion import Collector


def _removed_rows(collector: Collector) -> dict[str, set]:
    """The primary keys of every row the delete removes, by model label.

    Django loads only the rows it must handle one at a time (``data``); the rest it removes with one query per
    relation (``fast_deletes``: CASCADE children without delete signals or relations of their own, and many-to-many
    links). Both count, and a row reached by two paths counts once.
    """
    removed = defaultdict(set)
    for model, instances in collector.data.items():
        removed[model._meta.label].update(instance.pk for instance in instances)
    for queryset in collector.fast_deletes:
        removed[queryset.model._meta.label].update(queryset.values_list("pk", flat=True))
    return removed


def collect_cascade_impact(obj: models.Model) -> dict[str, Any]:
    """Enumerate related rows that would be touched by a cascade delete.

    Returns a dict with per-model counts for related rows and a total. The
    target row itself is excluded so the count reflects collateral damage only.
    """
    using = router.db_for_write(obj.__class__, instance=obj)
    collector = Collector(using=using)
    try:
        collector.collect([obj])
        removed = _removed_rows(collector)
    except Exception:
        return {"total": 0, "related": [], "error": "Could not enumerate cascade impact."}
    removed[obj.__class__._meta.label].discard(obj.pk)
    counts = {label: len(pks) for label, pks in removed.items() if pks}
    related = [
        {"model": label, "count": count}
        for label, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]
    return {"total": sum(counts.values()), "related": related}


def cascade_summary(base: str | None, cascade: dict[str, Any]) -> str | None:
    total = cascade.get("total") or 0
    if not total:
        return base
    related = cascade.get("related") or []
    parts = [f"{item['count']} {item['model']}" for item in related[:3]]
    suffix = ", ".join(parts)
    if len(related) > 3:
        suffix += ", ..."
    note = f"Cascade will also remove {total} related record(s): {suffix}."
    return f"{base.rstrip('.')}. {note}" if base else note


__all__ = [
    "cascade_summary",
    "collect_cascade_impact",
]
