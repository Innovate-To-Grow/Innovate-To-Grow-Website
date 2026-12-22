"""Delete many rows without holding a long transaction: a batch at a time, stopping early when asked.

``should_stop`` is the background worker's stop check (a deploy asks the worker to finish): the batch in flight
completes, the rest waits for the next run. With ``dry_run`` nothing changes and the match count is returned.

Each batch locks its rows first (``SELECT ... FOR UPDATE SKIP LOCKED`` on PostgreSQL), re-checking the filter: a row
that another transaction holds (a submission attaching a temporary upload at its expiry instant, a member saving a
draft) is skipped until the next run, and a row that changed since it was listed no longer matches. Without the lock
the delete, which goes by primary key, could remove a row another transaction had just made ineligible.
"""

from django.db import transaction

BATCH_SIZE = 500


def stopped(should_stop) -> bool:
    return bool(should_stop is not None and should_stop())


def chunked_ids(queryset, batch_size: int = BATCH_SIZE) -> list:
    return list(queryset.order_by().values_list("pk", flat=True)[:batch_size])


def _delete_batch(queryset, ids) -> int:
    with transaction.atomic():
        # ``of=("self",)`` keeps joined rows (a draft's form) unlocked; ``only`` keeps the model columns PostgreSQL
        # needs for FOR UPDATE OF. SQLite has no row locks and ignores all of it.
        locked = queryset.filter(pk__in=ids).order_by().select_for_update(skip_locked=True, of=("self",)).only("pk")
        locked_ids = [row.pk for row in locked]
        if not locked_ids:
            return 0
        _total, per_model = queryset.filter(pk__in=locked_ids).delete()
    return per_model.get(queryset.model._meta.label, 0)


def delete_in_batches(queryset, *, dry_run: bool = False, should_stop=None, batch_size: int = BATCH_SIZE) -> int:
    """Delete the rows ``queryset`` matches; returns how many of its model's rows went (or would go)."""
    if dry_run:
        return queryset.count()
    deleted = 0
    while True:
        ids = chunked_ids(queryset, batch_size)
        if not ids:
            break
        removed = _delete_batch(queryset, ids)
        deleted += removed
        if not removed or len(ids) < batch_size or stopped(should_stop):
            break
    return deleted
