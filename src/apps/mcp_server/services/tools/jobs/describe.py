"""What a client may see of a background job: never its payload, claim token or raw error."""

from django.utils import timezone

from apps.core.models import BackgroundJob

from ..sheets.common import public_error

Status = BackgroundJob.Status
ACTIVE = (Status.PENDING, Status.RETRY, Status.PROCESSING)


def phase(job) -> str:
    if job.status in (Status.PENDING, Status.RETRY):
        return "scheduled" if job.available_at > timezone.now() else "waiting for the worker"
    return {
        Status.PROCESSING: "running",
        Status.SUCCEEDED: "done",
        Status.FAILED: "failed",
        Status.UNCERTAIN: "stopped mid-run; needs review",
        Status.CANCELLED: "cancelled",
    }[job.status]


def job_summary(job) -> dict | None:
    if job is None:
        return None
    return {
        "job_id": str(job.pk),
        "kind": job.kind,
        "status": job.status,
        "phase": phase(job),
        "created_at": job.created_at,
        "available_at": job.available_at,
        "claimed_at": job.claimed_at,
        "completed_at": job.completed_at,
        "attempts": job.attempts,
        "max_attempts": job.max_attempts,
        "error": public_error(job.last_error) or None,
    }
