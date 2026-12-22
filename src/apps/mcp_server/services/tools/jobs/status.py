"""Background job progress and applicable review path, without exposing provider errors or job payloads."""

from ..core import Tool, register
from ..sheets.common import IDENTIFIER, check_fields, inputs, uuid_arg
from .access import change_blocker, job_revision, reachable_job, retry_blocker
from .describe import job_summary
from .links import owner_call_id


def export_review(ctx, job):
    """A private export can only be linked for its requester, under the export's own current grants."""
    from ...operations.framework.registry import OPERATIONS
    from ..admin.bridge.lookup import load_object
    from ..core import ToolError

    export_id = job.payload.get("export_id") if isinstance(job.payload, dict) else None
    try:
        ma, request = OPERATIONS["forms.export_status"].admin(ctx)
        obj = load_object(ma, request, export_id) if export_id else None
    except ToolError:
        obj = None
    if obj is not None:
        return {
            "review_operation": "forms.retry_export",
            "export_id": str(obj.pk),
            "retry_blocked": "Review this private export via forms.export_status. Only its requester can retry a failed export.",
        }
    return {"retry_blocked": "Private exports require the requester's current form grants."}


def job_status(ctx, arguments):
    check_fields(arguments, {"job_id"})
    job, kind, row, _ = reachable_job(ctx, uuid_arg(arguments, "job_id"))
    ctx.count_rows(1)
    if kind is None:
        from ...operations.protected.jobs import DELIVERY, OTHER
        from .kinds import refusal

        details = {"retry_blocked": refusal(job.kind)}
        if job.kind == "dynamic_forms.export_responses":
            details = export_review(ctx, job)
        elif job.kind == "event.ticket_email":
            details = {
                "retry_blocked": "Review uncertain sends in I2G Admin. For failures use get_ticket_email_status, then send_ticket_emails."
            }
        elif job.kind in DELIVERY | OTHER:
            details["review_operation"] = "jobs.retry"
        return {**job_summary(job), "error": None, "safe_to_retry": False, **details}
    result = {**job_summary(job), "label": kind.label, "queued_by_your_mcp_call": owner_call_id(ctx.user, job)}
    blocker = retry_blocker(ctx, job, kind, row) or change_blocker(ctx, job, kind, row)
    result["safe_to_retry"] = not blocker
    if blocker:
        result["retry_blocked"] = blocker
    else:
        result["retry_arguments"] = {"job_id": str(job.pk), "revision": job_revision(ctx, job, kind, row)}
    return result


register(
    Tool(
        name="get_background_job_status",
        title="Check a background job",
        description="Check the status, attempts and timing of any visible Background Job, with retry instructions "
        "for supported jobs. Never returns job payloads or credentials.",
        handler=job_status,
        input_schema=inputs(job_id=IDENTIFIER),
    ),
)
