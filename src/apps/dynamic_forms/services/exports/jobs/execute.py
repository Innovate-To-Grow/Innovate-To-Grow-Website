"""Run one export: re-check the requester's permission, build the file with bounded memory, store it privately.

Shared by the background job (``handler``) and the in-process fallback (``dispatch``). Outcomes:
- completed: the file is on private storage; it expires ``EXPORT_FILE_TTL`` after completion;
- failed "Permission was revoked.": the requester no longer holds the needed capabilities (or was deleted);
- ``RetryableExportError``: a temporary storage/database failure; the job framework retries the whole export;
- ``ExportFailed``: any other error; the row is failed with a generic message (details never logged: they may
  quote answers);
- ``ExportCancelled``: the row was deleted or stopped running meanwhile; nothing is written.
"""

import logging
import os
import tempfile

from django.core.files import File

from apps.core.services.background_jobs import JobClaimLost
from apps.core.services.background_jobs.errors import is_known_transient
from apps.dynamic_forms.constants import ExportStatus
from apps.dynamic_forms.models import DynamicFormExport

from ..requests.access import can_run_export
from .build import build_artifact
from .errors import (
    BUILD_FAILED,
    PERMISSION_REVOKED,
    ExportCancelled,
    ExportFailed,
    RetryableExportError,
    SelectionChanged,
)
from .responses import load_selection
from .state import ACTIVE_STATUSES, Progress, mark_completed, mark_failed, mark_running

logger = logging.getLogger(__name__)
SKIPPED = "skipped"


def _discard_file(export) -> None:
    try:
        export.file.storage.delete(export.file.name)
    except Exception:  # noqa: BLE001 - best effort: the cleanup task never sees an unreferenced key, log it.
        logger.warning("Could not delete the file of abandoned dynamic form export %s", export.pk)


def _store(export, result, processed: int) -> None:
    size = os.path.getsize(result.path)
    with open(result.path, "rb") as handle:
        export.file.save(result.filename, File(handle), save=False)
    stored = mark_completed(
        export.pk,
        name=export.file.name,
        filename=result.filename,
        size=size,
        processed=processed,
        omissions=result.omissions,
    )
    if not stored:
        _discard_file(export)
        raise ExportCancelled


def _run(export, heartbeat) -> str:
    if not can_run_export(export.requested_by, export.form, export.format):
        mark_failed(export.pk, PERMISSION_REVOKED)
        return ExportStatus.FAILED
    selection = load_selection(export)
    if not mark_running(export.pk, selection.total):
        raise ExportCancelled
    progress = Progress(export.pk, heartbeat)
    with tempfile.TemporaryDirectory(prefix="dynamic-form-export-") as workdir:
        result = build_artifact(export, selection, workdir=workdir, progress=progress)
        progress.flush()
        _store(export, result, progress.processed)
    return ExportStatus.COMPLETED


def execute_export(export_id, *, heartbeat=None) -> str:
    """Build export ``export_id`` if it is queued (or was interrupted while running); returns the final status,
    or "skipped" when there is nothing to do. ``heartbeat()`` is called with every progress write."""
    export = DynamicFormExport.objects.select_related("form", "requested_by").filter(pk=export_id).first()
    if export is None or export.status not in ACTIVE_STATUSES:
        return SKIPPED
    try:
        try:
            return _run(export, heartbeat)
        except SelectionChanged:
            # Rebuild the sheets and archive together. Further churn follows the ordinary retry policy.
            return _run(export, heartbeat)
    except (ExportCancelled, RetryableExportError, JobClaimLost):
        raise
    except Exception as exc:  # noqa: BLE001 - every failure must leave the export in a final, explained state.
        if is_known_transient(exc):
            raise RetryableExportError from None
        logger.error("Dynamic form export %s failed (%s)", export.pk, exc.__class__.__name__)
        mark_failed(export.pk, BUILD_FAILED)
        raise ExportFailed from None
