"""``retry_background_job``: requeue one failed Google Sheet sync job through the queue's own retry."""

from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import retry_job
from apps.mcp_server.models import McpJobLink

from ..core import APPROVAL_NOTE, FULL, Tool, ToolError, register
from ..sheets.common import IDENTIFIER, REVISION, check_fields, check_revision, inputs, require_admin, uuid_arg
from .access import job_revision, reachable_job, retry_blocker
from .describe import job_summary
from .kinds import KINDS, refusal
from .links import link_job


def _checked(ctx, arguments):
    """The locked job and its kind, target and admin for a retry that may run now, else ToolError."""
    check_fields(arguments, {"job_id", "revision"})
    job, kind, row, admin = _reachable(ctx, uuid_arg(arguments, "job_id"))
    kind.lock(job, row)  # the lock the queueing tools take: no other request queues this sheet meanwhile
    if reason := retry_blocker(ctx, job, kind, row):
        raise ToolError(f"Not retried. {reason}")
    check_revision(arguments["revision"], job_revision(ctx, job, kind, row), "get_background_job_status")
    return job, kind, admin


def preview_retry(ctx, arguments):
    """What the Admin approves: which sync job runs again and why it failed."""
    job, kind, _ = _checked(ctx, arguments)
    return {
        "action": f"Run this {kind.label} job again: the worker rewrites the Google Sheet. Cannot be undone.",
        "job": job_summary(job),
    }


def retry(ctx, arguments):
    job, kind, (model_admin, request) = _checked(ctx, arguments)
    if not retry_job(job):
        raise ToolError("Not retried: the job changed state. Check it again with get_background_job_status.")
    link_job(ctx, job, McpJobLink.Action.RETRIED)
    note = f"Retried {kind.label} job {job.pk}: the worker rewrites the Google Sheet again. Cannot be undone."
    model_admin.log_change(request, job, note)
    ctx.note_side_effect(note)
    return {"status": "queued for retry", "job": job_summary(job), "next_step": "Check get_background_job_status."}


def _reachable(ctx, job_id):
    """The locked job, or ToolError; a job of a kind MCP never retries says why (an Admin can see it anyway)."""
    require_admin(ctx, BackgroundJob, "view")
    kind_name = BackgroundJob.objects.filter(pk=job_id).values_list("kind", flat=True).first()
    if kind_name is not None and kind_name not in KINDS:
        raise ToolError(f"Not retried. {refusal(kind_name)}")
    return reachable_job(ctx, job_id, permission="change", lock=True)


register(
    Tool(
        name="retry_background_job",
        title="Retry a failed Google Sheet sync job",
        description="Requeue one failed member or registration sheet sync job, using retry_arguments from "
        "get_background_job_status (the revision stops a retry of a job that changed since). Refuses jobs that "
        "succeeded, are queued, running or cancelled, duplicates of queued work, and every email, SMS or other "
        "kind. Attempts are not reset, so a rerun that fails again "
        "usually stops at once instead of backing off. The sync rewrites the Google Sheet and cannot be undone."
        + APPROVAL_NOTE,
        approval_reason="Runs a Google Sheet sync job again, rewriting the sheet; this cannot be undone.",
        preview=preview_retry,
        access=FULL,
        requires_sheet_sync=True,
        side_effects="Reruns a Google Sheet sync that rewrites the sheet.",
        idempotent=False,
        handler=retry,
        input_schema=inputs(job_id=IDENTIFIER, revision=REVISION),
    ),
)
