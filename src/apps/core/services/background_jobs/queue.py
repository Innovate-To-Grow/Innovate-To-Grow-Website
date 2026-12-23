from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core.models import BackgroundJob
from apps.core.services.delivery_rates.rules.defaults import section

from .registry import job_priority

# A finished job is deleted this long after it finished: the window the bounce scan, trace, ingest, intake and export
# purges use (the inbox poll, queued every few minutes, keeps its finished jobs a day).
FINISHED_JOB_RETENTION = timedelta(days=7)
PURGE_BATCH_SIZE = 1000
# ``uncertain`` is not finished: the provider may have taken the delivery, so the job waits for an Admin however old.
_FINISHED = (BackgroundJob.Status.SUCCEEDED, BackgroundJob.Status.FAILED, BackgroundJob.Status.CANCELLED)


def jobs_enabled() -> bool:
    return bool(getattr(settings, "BACKGROUND_JOBS_ENABLED", False))


def enqueue_job(
    *,
    kind: str,
    dedupe_key: str,
    payload: Mapping,
    can_retry_after_claim: bool = True,
    max_attempts: int | None = None,
    available_at=None,
    priority: int | None = None,
) -> tuple[BackgroundJob, bool]:
    """Create one durable job, returning the existing row on duplicate enqueue.

    ``max_attempts`` defaults to ``DELIVERY_RATES["jobs"]["default_max_attempts"]`` and ``priority`` to the kind's
    registered priority.
    """
    if not kind or not dedupe_key:
        raise ValueError("Background jobs require non-empty kind and dedupe_key values.")
    if not isinstance(payload, Mapping):
        raise TypeError("Background job payload must be a mapping.")
    attempts = section("jobs")["default_max_attempts"] if max_attempts is None else max_attempts
    with transaction.atomic():
        return BackgroundJob.objects.get_or_create(
            kind=kind,
            dedupe_key=dedupe_key,
            defaults={
                "payload": dict(payload),
                "can_retry_after_claim": can_retry_after_claim,
                "max_attempts": max(1, attempts),
                "available_at": available_at or timezone.now(),
                "priority": job_priority(kind) if priority is None else priority,
            },
        )


def retry_job(job: BackgroundJob) -> bool:
    """Explicitly requeue a terminal job, including uncertain deliveries."""
    now = timezone.now()
    with transaction.atomic():
        current = (
            BackgroundJob.objects.select_for_update()
            .filter(
                pk=job.pk,
                status__in=[
                    BackgroundJob.Status.FAILED,
                    BackgroundJob.Status.UNCERTAIN,
                ],
            )
            .first()
        )
        if current is None:
            return False
        current.status = BackgroundJob.Status.RETRY
        current.available_at = now
        current.claim_token = None
        current.claimed_at = None
        current.provider_call_started_at = None
        current.completed_at = None
        current.last_error = ""
        current.updated_at = now
        current.save(
            update_fields=[
                "status",
                "available_at",
                "claim_token",
                "claimed_at",
                "provider_call_started_at",
                "completed_at",
                "last_error",
                "updated_at",
            ]
        )
        from .registry import notify_job_state

        # Keep the durable transition and any domain mirror in one transaction.
        # Other workers cannot observe RETRY until the recipient log is ready.
        notify_job_state(current)
        job.refresh_from_db()
    return True


def purge_finished_jobs_of_kinds(
    kinds: Iterable[str],
    *,
    now: datetime | None = None,
    batch_size: int = PURGE_BATCH_SIZE,
    should_stop: Callable[[], bool] | None = None,
) -> dict[str, int]:
    """Delete the finished jobs of ``kinds`` that finished more than ``FINISHED_JOB_RETENTION`` ago; returns how many
    went, per kind.

    Finished is succeeded, failed or cancelled, judged by ``completed_at`` (every move into those states sets it).
    Waiting, running and uncertain jobs are never touched, whatever their age. This is the generic form of the per-kind
    ``purge_finished_jobs`` of the scan, poll, ingest and intake jobs, for kinds that have none; the caller names the
    kinds because a kind may rely on its finished rows (its dedupe key, a ledger) and must not be purged blindly.

    Jobs go ``batch_size`` at a time, each batch in its own transaction, and ``should_stop`` (the worker's shutdown
    flag) is asked before every batch: a stop request ends the purge after the batch in flight, and the next run
    carries on.
    """
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1.")
    cutoff = (now or timezone.now()) - FINISHED_JOB_RETENTION
    return {
        kind: _purge_kind(
            BackgroundJob.objects.filter(kind=kind, status__in=_FINISHED, completed_at__lt=cutoff),
            batch_size,
            should_stop,
        )
        for kind in kinds
    }


def _purge_kind(finished, batch_size: int, should_stop: Callable[[], bool] | None) -> int:
    purged = 0
    while not (should_stop is not None and should_stop()):
        # ``order_by()`` drops the default ordering, which would sort every finished job of the kind.
        ids = list(finished.order_by().values_list("pk", flat=True)[:batch_size])
        if not ids:
            break
        removed = _delete_batch(finished, ids)
        purged += removed
        if not removed or len(ids) < batch_size:
            break
    return purged


def _delete_batch(finished, ids) -> int:
    with transaction.atomic():
        # Lock the batch and look at it again: a job an Admin retried since it was listed is waiting again and stays
        # (``retry_job`` takes the same row lock), and one that another transaction holds waits for the next run.
        due = finished.filter(pk__in=ids).order_by().select_for_update(skip_locked=True)
        locked = list(due.values_list("pk", flat=True))
        if locked:
            # ``delete()``, not a raw DELETE: other tables point at a job (an MCP call's link goes with it, and the
            # registration sheet sync forgets it as its ``pending_job``).
            BackgroundJob.objects.filter(pk__in=locked).delete()
    return len(locked)
