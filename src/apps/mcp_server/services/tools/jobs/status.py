"""``get_background_job_status``: one sheet sync job's progress, failure and whether a retry is safe."""

from ..core import Tool, register
from ..sheets.common import IDENTIFIER, check_fields, inputs, uuid_arg
from .access import change_blocker, job_revision, reachable_job, retry_blocker
from .describe import job_summary
from .links import owner_call_id


def job_status(ctx, arguments):
    check_fields(arguments, {"job_id"})
    job, kind, row, _ = reachable_job(ctx, uuid_arg(arguments, "job_id"))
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
        title="Check a Google Sheet sync job",
        description="Get the state, timing, attempts and failure reason of a member or registration sheet sync job "
        "(the job_id comes from sync_member_sheet, sync_registration_sheet, their status tools or an Admin), and "
        "whether it can be safely retried. Other kinds of jobs are not available. Changes nothing.",
        handler=job_status,
        input_schema=inputs(job_id=IDENTIFIER),
    ),
)
