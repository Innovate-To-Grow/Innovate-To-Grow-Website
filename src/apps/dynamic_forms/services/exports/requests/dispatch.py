"""Start building an export: a durable background job, or (when ``BACKGROUND_JOBS_ENABLED`` is off) a daemon thread
started after the request's transaction commits.

The thread fallback does not survive a process restart: the cleanup task fails exports that stay queued or running
for a day. Setting ``DYNAMIC_FORMS_EXPORTS_RUN_SYNC = True`` runs the fallback synchronously in the on-commit
callback instead of a thread (tests use it with ``captureOnCommitCallbacks(execute=True)``).
"""

import logging

from django.conf import settings
from django.db import transaction

from apps.core.services.background_jobs import enqueue_job, jobs_enabled
from apps.core.services.helpers.in_process import start_in_process_task

from ..jobs.errors import NOT_STARTED, TEMPORARY_FAILURE, ExportCancelled, ExportFailed, RetryableExportError
from ..jobs.execute import execute_export as _execute
from ..jobs.kind import EXPORT_JOB_KIND, EXPORT_MAX_ATTEMPTS
from ..jobs.state import mark_failed

logger = logging.getLogger(__name__)
SYNC_SETTING = "DYNAMIC_FORMS_EXPORTS_RUN_SYNC"


def export_dedupe_key(export, *, retry_token: str = "") -> str:
    key = f"dynamic-form-export:{export.pk}"
    return f"{key}:retry:{retry_token}" if retry_token else key


def run_export_inline(export_id) -> None:
    """The fallback runner: one attempt; a temporary failure fails the export (the admin can retry it)."""
    try:
        _execute(export_id)
    except RetryableExportError:
        mark_failed(export_id, TEMPORARY_FAILURE)
    except (ExportCancelled, ExportFailed):
        return


def _start_inline(export_id: str) -> None:
    if getattr(settings, SYNC_SETTING, False):
        run_export_inline(export_id)
        return
    thread = start_in_process_task(
        run_export_inline, export_id, name=f"dynamic-form-export-{export_id[:8]}", best_effort_start=True
    )
    if thread is None:
        mark_failed(export_id, NOT_STARTED)


def dispatch_export(export, *, dedupe_key: str) -> None:
    """Queue ``export`` (call inside the transaction that created or reset it); only its id enters the job."""
    if jobs_enabled():
        enqueue_job(
            kind=EXPORT_JOB_KIND,
            dedupe_key=dedupe_key,
            payload={"export_id": str(export.pk)},
            max_attempts=EXPORT_MAX_ATTEMPTS,
        )
        return
    export_id = str(export.pk)
    transaction.on_commit(lambda: _start_inline(export_id), robust=True)
