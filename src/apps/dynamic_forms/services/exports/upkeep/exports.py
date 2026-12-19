"""Retention of response exports (DESIGN 11) and of their finished background jobs.

- An export that stopped moving failed: it becomes "failed" so its requester can retry it. A running export writes
  its progress every few seconds, so one silent for an hour is dead (its in-process thread died with a web process
  restarted by a deploy, or its worker was killed); a queued one gets a day (the worker may be busy or down).
- A completed export expires ``EXPORT_FILE_TTL`` (7 days) after completion: the file is deleted and the row kept as
  "expired" for the audit trail.
- Expired and failed rows are deleted ``EXPORT_ROW_RETENTION`` (90 days) after they finished.
- Finished ``dynamic_forms.export_responses`` jobs are deleted after a week, like the other job kinds' purges.
"""

from datetime import timedelta

from django.db import transaction
from django.db.models import Q

from apps.core.models import BackgroundJob
from apps.dynamic_forms.constants import EXPORT_ROW_RETENTION, ExportStatus
from apps.dynamic_forms.models import DynamicFormExport

from ..jobs.errors import STALLED
from ..jobs.kind import EXPORT_JOB_KIND
from .batches import BATCH_SIZE, delete_in_batches, stopped
from .files import delete_stored_file

STALL_AFTER = {ExportStatus.QUEUED: timedelta(days=1), ExportStatus.RUNNING: timedelta(hours=1)}
FINISHED_JOB_RETENTION = timedelta(days=7)
FINISHED_JOB_STATUSES = (BackgroundJob.Status.SUCCEEDED, BackgroundJob.Status.FAILED, BackgroundJob.Status.CANCELLED)


def fail_stalled_exports(*, now, dry_run=False, should_stop=None) -> int:
    silent = Q()
    for status, after in STALL_AFTER.items():
        silent |= Q(status=status, updated_at__lte=now - after)
    stalled = DynamicFormExport.objects.filter(silent)
    if dry_run:
        return stalled.count()
    return stalled.update(status=ExportStatus.FAILED, error=STALLED, completed_at=now, updated_at=now)


def _expire_batch(ids, now) -> list[tuple]:
    with transaction.atomic():
        rows = list(
            DynamicFormExport.objects.select_for_update()
            .filter(pk__in=ids, status=ExportStatus.COMPLETED, expires_at__lte=now)
            .values_list("pk", "file")
        )
        DynamicFormExport.objects.filter(pk__in=[pk for pk, _name in rows]).update(
            status=ExportStatus.EXPIRED, file="", updated_at=now
        )
    return rows


def expire_exports(*, now, dry_run=False, should_stop=None) -> int:
    """Expire completed exports past ``expires_at``: delete the file, keep the row as "expired"."""
    due = DynamicFormExport.objects.filter(status=ExportStatus.COMPLETED, expires_at__lte=now)
    if dry_run:
        return due.count()
    storage = DynamicFormExport._meta.get_field("file").storage
    expired = 0
    while ids := list(due.order_by().values_list("pk", flat=True)[:BATCH_SIZE]):
        rows = _expire_batch(ids, now)
        for _pk, name in rows:
            delete_stored_file(storage, name)
        expired += len(rows)
        if not rows or len(ids) < BATCH_SIZE or stopped(should_stop):
            break
    return expired


def old_export_rows(now):
    cutoff = now - EXPORT_ROW_RETENTION
    finished = Q(completed_at__lte=cutoff) | Q(completed_at__isnull=True, created_at__lte=cutoff)
    return DynamicFormExport.objects.filter(finished, status__in=(ExportStatus.EXPIRED, ExportStatus.FAILED))


def delete_old_export_rows(*, now, dry_run=False, should_stop=None) -> int:
    return delete_in_batches(old_export_rows(now), dry_run=dry_run, should_stop=should_stop)


def purge_finished_export_jobs(*, now, dry_run=False, should_stop=None) -> int:
    finished = BackgroundJob.objects.filter(
        kind=EXPORT_JOB_KIND, status__in=FINISHED_JOB_STATUSES, completed_at__lte=now - FINISHED_JOB_RETENTION
    )
    return delete_in_batches(finished, dry_run=dry_run, should_stop=should_stop)
