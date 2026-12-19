"""Status transitions of an export row, each a compare-and-set on the current status.

The builder runs outside a transaction (progress must be visible while it works), so every write names the
status it expects: a row deleted or changed by someone else is never overwritten.
"""

import time

from django.utils import timezone

from apps.dynamic_forms.constants import EXPORT_FILE_TTL, ExportStatus
from apps.dynamic_forms.models import DynamicFormExport

from .errors import ExportCancelled

ACTIVE_STATUSES = (ExportStatus.QUEUED, ExportStatus.RUNNING)
PROGRESS_EVERY = 25
PROGRESS_SECONDS = 2.0


def mark_running(export_id, total: int) -> bool:
    now = timezone.now()
    updated = DynamicFormExport.objects.filter(pk=export_id, status__in=ACTIVE_STATUSES).update(
        status=ExportStatus.RUNNING, started_at=now, processed=0, total=total, error="", omissions=[], updated_at=now
    )
    return updated == 1


def mark_failed(export_id, message: str) -> bool:
    now = timezone.now()
    updated = DynamicFormExport.objects.filter(pk=export_id, status__in=ACTIVE_STATUSES).update(
        status=ExportStatus.FAILED, error=message, completed_at=now, updated_at=now
    )
    return updated == 1


def mark_completed(export_id, *, name: str, filename: str, size: int, processed: int, omissions: list) -> bool:
    now = timezone.now()
    updated = DynamicFormExport.objects.filter(pk=export_id, status=ExportStatus.RUNNING).update(
        status=ExportStatus.COMPLETED,
        file=name,
        filename=filename,
        size=size,
        processed=processed,
        omissions=omissions,
        error="",
        completed_at=now,
        expires_at=now + EXPORT_FILE_TTL,
        updated_at=now,
    )
    return updated == 1


class Progress:
    """Counts processed responses and writes the count every few rows or seconds (and refreshes the job's claim)."""

    def __init__(self, export_id, heartbeat=None):
        self.export_id = export_id
        self.processed = 0
        self._heartbeat = heartbeat
        self._flushed_at = time.monotonic()

    def advance(self) -> None:
        self.processed += 1
        if self.processed % PROGRESS_EVERY == 0 or time.monotonic() - self._flushed_at >= PROGRESS_SECONDS:
            self.flush()

    def flush(self) -> None:
        """Write the count; raises ``ExportCancelled`` when the export was deleted or stopped running."""
        if self._heartbeat is not None:
            self._heartbeat()
        now = timezone.now()
        updated = DynamicFormExport.objects.filter(pk=self.export_id, status=ExportStatus.RUNNING).update(
            processed=self.processed, updated_at=now
        )
        self._flushed_at = time.monotonic()
        if not updated:
            raise ExportCancelled
