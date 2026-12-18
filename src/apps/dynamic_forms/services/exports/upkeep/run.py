"""The dynamic forms cleanup: one pass over every retention rule (DESIGN 11), in a fixed order.

Run hourly by the background worker (``apps.core.management.operations.worker_maintenance``) and on demand with
``manage.py dynamic_forms_cleanup [--dry-run]``. The result holds counts only, keyed as ``CLEANUP_STEPS`` names them.
A stop request (``should_stop``) ends the pass after the batch in flight; the remaining steps report 0.
"""

from django.utils import timezone

from .batches import stopped
from .exports import delete_old_export_rows, expire_exports, fail_stalled_exports, purge_finished_export_jobs
from .records import delete_old_audit_events, delete_stale_drafts
from .uploads import purge_rejected_uploads, purge_temporary_uploads

CLEANUP_STEPS = (
    ("temporary_uploads", "expired temporary uploads deleted", purge_temporary_uploads),
    ("rejected_uploads", "rejected uploads deleted", purge_rejected_uploads),
    ("stalled_exports", "stalled exports failed", fail_stalled_exports),
    ("expired_exports", "export files expired", expire_exports),
    ("export_rows", "old export rows deleted", delete_old_export_rows),
    ("export_jobs", "finished export jobs deleted", purge_finished_export_jobs),
    ("response_drafts", "stale response drafts deleted", delete_stale_drafts),
    ("audit_events", "audit events older than two years deleted", delete_old_audit_events),
)


def empty_result() -> dict[str, int]:
    return {key: 0 for key, _label, _step in CLEANUP_STEPS}


def run_cleanup(*, now=None, dry_run: bool = False, should_stop=None) -> dict[str, int]:
    """Apply every retention rule; returns ``{step: count}`` (what would change, with ``dry_run``)."""
    now = now or timezone.now()
    result = empty_result()
    for key, _label, step in CLEANUP_STEPS:
        if stopped(should_stop):
            break
        result[key] = step(now=now, dry_run=dry_run, should_stop=should_stop)
    return result


def summary_lines(result: dict) -> list[str]:
    """``"<label>: <count>"`` per step, for the management command."""
    return [f"{label}: {int(result.get(key, 0))}" for key, label, _step in CLEANUP_STEPS]
