"""Which jobs a client may see and when a retry is safe. A job is reachable only when its kind is one MCP manages
(``kinds.KINDS``), the owner may view background jobs in I2G Admin, and the owner has the I2G Admin permission over
what the job writes (the member sheet settings, the job's event)."""

from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import jobs_enabled

from ..core import PermissionDeniedError, ToolError
from ..sheets.common import require_admin, revision
from .kinds import KINDS

Status = BackgroundJob.Status
NOT_AVAILABLE = (
    "That job is not available over MCP for this operation. Check its ID, your access and the job's retry "
    "instructions in get_background_job_status or I2G Admin."
)
OPT_IN_LABELS = {
    "allow_sheet_sync": "Google Sheet syncs and background job retries",
    "allow_delivery": "campaign sends and registration sheet sync",
}
STATUS_REASONS = {
    Status.SUCCEEDED: "it already succeeded.",
    Status.PROCESSING: "it is running now.",
    Status.PENDING: "it is already queued.",
    Status.RETRY: "it is already queued for another attempt.",
    Status.CANCELLED: "it was cancelled (a newer sync replaced it, or an Admin stopped it). Queue a fresh sync instead.",
}


def reachable_job(ctx, job_id, *, permission: str = "view", lock: bool = False):
    """``(job, kind, row, admin)`` for a job this owner may see (``view``) or act on (``change``), else ToolError;
    ``admin`` is the BackgroundJob ``(model_admin, request)`` for the history entry of a change."""
    admin = require_admin(ctx, BackgroundJob, "view")
    jobs = BackgroundJob.objects.select_for_update() if lock else BackgroundJob.objects
    job = jobs.filter(pk=job_id).first()
    kind = KINDS.get(job.kind) if job is not None else None
    if job is not None:
        ma, request = admin
        if not ma.get_queryset(request).filter(pk=job.pk).exists():
            raise ToolError(NOT_AVAILABLE)
        require_admin(ctx, BackgroundJob, "view", job)
        if kind is None and permission == "view":
            return job, None, None, admin
    if kind is None:
        raise ToolError(NOT_AVAILABLE)
    model, row = kind.target(job)
    require_admin(ctx, model, permission, row)
    return job, kind, row, admin


def change_blocker(ctx, job, kind, row) -> str:
    """Why this owner may see the job but not retry it (no change permission over what it writes), or ""."""
    model, _ = kind.target(job)
    try:
        require_admin(ctx, model, "change", row)
    except PermissionDeniedError as exc:
        return f"You cannot retry it: {exc}"
    return ""


def retry_blocker(ctx, job, kind, row) -> str:
    """Why retrying ``job`` now is refused, or "" when it is safe."""
    if job.status in STATUS_REASONS:
        return f"This job cannot be retried: {STATUS_REASONS[job.status]}"
    for opt_in in kind.opt_ins:
        if not getattr(ctx.connection, opt_in):
            return f"This connection was not granted {OPT_IN_LABELS[opt_in]}; reconnect with that option."
    if not jobs_enabled():
        return "Background jobs are not enabled on this server."
    if reason := kind.blocked(job, row):
        return reason
    duplicate = kind.duplicates(job).order_by("created_at").first()
    if duplicate is not None:
        return f"Another {kind.label} job ({duplicate.pk}) is already {duplicate.get_status_display().lower()}."
    return ""


def job_revision(ctx, job, kind, row) -> str:
    """The job's state and where it writes: a retry approved for one sheet never runs against another."""
    state = {"job": str(job.pk), "status": job.status, "attempts": job.attempts, "updated": job.updated_at}
    return revision(ctx, "job", {**state, "destination": kind.destination(job, row)})
