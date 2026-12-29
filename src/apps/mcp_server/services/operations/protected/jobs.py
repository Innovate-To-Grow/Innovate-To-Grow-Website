"""Explicit, reviewed job retries. No job creation from payloads, queue names or handler paths."""

from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import jobs_enabled, retry_job
from apps.core.services.background_jobs.registry import registered_job_kinds
from apps.event.models import EventRegistration
from apps.event.services.ticket.jobs import ticket_delivery_revision
from apps.mcp_server.models import McpJobLink

from ...tools.admin.related.selection import selected_rows
from ...tools.core import PermissionDeniedError, ToolError
from ...tools.delivery import ticket_state
from ...tools.jobs.access import reachable_job, retry_blocker
from ...tools.jobs.kinds import KINDS
from ...tools.jobs.links import link_job
from ...tools.sheets.common import require_admin, uuid_arg
from ..framework.registry import PKS, Plan, register_operation

# New workers require a separate review even though they are listed for status automatically.
DELIVERY = {
    "authn.notification_email",
    ticket_state.KIND,
    "mail.email_recipient",
    "mail.sms_recipient",
    "mail.ticket_sms",
    "helpdesk.send_reply",
    "helpdesk.notify_staff",
    "helpdesk.ingest_inbound",
    "helpdesk.intake_scan",
}
OTHER = {
    "cms.amplify_redirects",
    "core.email_bounce_scan",
    "core.email_delivery_trace",
    "mail.inbox_poll",
}


def check_job(inv, job):
    if job.kind in KINDS:
        job, kind, row, _ = reachable_job(inv.ctx, job.pk, permission="change", lock=True)
        kind.lock(job, row)
        if reason := retry_blocker(inv.ctx, job, kind, row):
            raise ToolError(reason)
        inv.ctx.bind_state(kind.destination(job, row))
        return
    if job.kind not in DELIVERY | OTHER or job.kind not in registered_job_kinds():
        raise ToolError("Use forms.retry_export for a private response export. Review any unrecognized kind in Admin.")
    if job.kind in DELIVERY and not inv.ctx.connection.allow_delivery:
        raise PermissionDeniedError("A retry may send a real message. Reconnect with the delivery opt-in.")
    # (kind, dedupe_key) is globally unique. retry_job updates the locked row in place.


def _ticket_revisions(inv, queue):
    """Bind retries of initial sends to the recipients and ticket that were reviewed."""
    tickets = [job for job in queue if job.kind == ticket_state.KIND]
    if not tickets:
        return {}
    ids = [uuid_arg(job.payload if isinstance(job.payload, dict) else {}, "registration_id") for job in tickets]
    ma, request = require_admin(inv.ctx, EventRegistration, "change")
    rows = ticket_state.load(ma, request, ids, "change")
    revisions = {}
    for job, row in zip(tickets, rows, strict=True):
        current = ticket_delivery_revision(row)
        if job.payload.get("delivery_revision", current) != current:
            raise ToolError("The ticket or its delivery details changed. Review the registration before sending.")
        revisions[str(job.pk)] = current
    inv.ctx.bind_state(revisions)
    return revisions


@register_operation(
    "jobs.retry",
    "Requeue reviewed failed or uncertain work. A prior delivery may already have reached people.",
    "core.BackgroundJob",
    permission="view",
    fields={"pks": PKS},
    actions=("retry_selected_jobs",),
)
def retry(inv):
    if not jobs_enabled() or "retry_selected_jobs" not in inv.ma.get_actions(inv.request):
        raise ToolError("Background job retries are not available.")
    _, jobs = selected_rows(inv.ma, inv.request, inv.params["pks"], permission="view")
    # As on the changelist, a mixed selection only requeues failures. Keep the rest in the
    # decision's revision so a new failure in the selection cannot silently join an approved batch.
    selected = sorted(jobs, key=lambda job: str(job.pk))
    inv.ctx.bind_rows(selected)
    queue = [job for job in selected if job.status in {BackgroundJob.Status.FAILED, BackgroundJob.Status.UNCERTAIN}]
    if not queue:
        raise ToolError("Only failed or uncertain jobs may be retried.")
    skipped = [str(job.pk) for job in selected if job not in queue]
    for job in queue:
        check_job(inv, job)
    revisions = _ticket_revisions(inv, queue)
    review = [
        {"job_id": str(job.pk), "kind": job.kind, "status": job.status, "attempts": job.attempts} for job in queue
    ]

    def commit():
        for job in queue:
            check_job(inv, job)
            # The selected jobs are locked. Persist the reviewed version in the same
            # transaction as the retry so the worker can reject later changes too.
            if job.kind == ticket_state.KIND and "delivery_revision" not in job.payload:
                job.payload = {**job.payload, "delivery_revision": revisions[str(job.pk)]}
                job.save(update_fields=["payload"])
            if not retry_job(job):
                raise ToolError("The job changed. Check its status before retrying.")
            link_job(inv.ctx, job, McpJobLink.Action.RETRIED)
            inv.ma.log_change(inv.request, job, "Explicitly retried through MCP after Admin review.")
        return {"queued": [str(job.pk) for job in queue], "skipped": skipped}

    return Plan(
        {
            "jobs": review,
            "skipped": skipped,
            "duplicate_risk": any(j.kind in DELIVERY or j.status == BackgroundJob.Status.UNCERTAIN for j in queue),
        },
        commit,
    )
