"""The ``dynamic_forms.export_responses`` background job (``kind.py``; registered in ``DynamicFormsConfig.ready()``).

The payload holds the export id only. The handler verifies its claim before working and refreshes it with every
progress write, so a long export is not recovered as stale while it runs; a lost claim stops the work. Temporary
failures become ``TransientJobError`` (the worker retries with backoff, up to ``EXPORT_MAX_ATTEMPTS``); the state
handler mirrors retries and final failures onto the export row.
"""

import uuid

from django.db import transaction
from django.utils import timezone

from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import JobClaimLost, PermanentJobError, TransientJobError
from apps.dynamic_forms.constants import ExportStatus
from apps.dynamic_forms.models import DynamicFormExport

from .errors import CANCELLED, RETRIES_EXHAUSTED, RETRYING, ExportCancelled, ExportFailed, RetryableExportError
from .execute import execute_export
from .state import ACTIVE_STATUSES


def export_id_from(payload) -> str | None:
    value = payload.get("export_id") if isinstance(payload, dict) else None
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        return None


class ClaimHeartbeat:
    """Refresh the job's claim; raises ``JobClaimLost`` once another worker (or stale recovery) took it over."""

    def __init__(self, job):
        self._job = job

    def __call__(self) -> None:
        refreshed = BackgroundJob.objects.filter(
            pk=self._job.pk, status=BackgroundJob.Status.PROCESSING, claim_token=self._job.claim_token
        ).update(claimed_at=timezone.now())
        if not refreshed:
            raise JobClaimLost("The export job lost its claim.")


def run_export_job(job) -> None:
    export_id = export_id_from(job.payload)
    if export_id is None:
        raise PermanentJobError("Invalid export job payload.")
    heartbeat = ClaimHeartbeat(job)
    heartbeat()
    try:
        execute_export(export_id, heartbeat=heartbeat)
    except ExportCancelled:
        return
    except RetryableExportError:
        raise TransientJobError("A temporary error interrupted the export.") from None
    except ExportFailed:
        raise PermanentJobError("The export could not be created.") from None


_MIRRORED = {
    BackgroundJob.Status.RETRY: (ExportStatus.QUEUED, RETRYING),
    BackgroundJob.Status.FAILED: (ExportStatus.FAILED, RETRIES_EXHAUSTED),
    BackgroundJob.Status.UNCERTAIN: (ExportStatus.FAILED, RETRIES_EXHAUSTED),
    BackgroundJob.Status.CANCELLED: (ExportStatus.FAILED, CANCELLED),
}


def mirror_export_job_state(job) -> None:
    """Show a retry ("queued" with a note) or a final job failure on the export, unless it already finished."""
    target = _MIRRORED.get(job.status)
    export_id = export_id_from(job.payload)
    if target is None or export_id is None:
        return
    status, message = target
    with transaction.atomic():
        export = DynamicFormExport.objects.select_for_update().filter(pk=export_id).first()
        if export is None or export.status not in ACTIVE_STATUSES:
            return
        now = timezone.now()
        export.status, export.error, export.updated_at = status, message, now
        fields = ["status", "error", "updated_at"]
        if status == ExportStatus.FAILED:
            export.completed_at = now
            fields.append("completed_at")
        export.save(update_fields=fields)
