"""The member Google Sheet: its sync status, and a queued full rewrite of it. Only the saved I2G Admin settings choose
the sheet; no argument names one. The rewrite runs on the background worker through the existing sync, which writes
every member's row with formula-safe values."""

from django.contrib.auth import get_user_model

from apps.authn.models import MemberSheetSyncConfig, MemberSheetSyncLog
from apps.authn.services.members.sheet_sync.scheduler import MEMBER_SHEET_JOB_KIND, enqueue_member_sheet_sync
from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import jobs_enabled
from apps.mcp_server.models import McpJobLink

from ..core import APPROVAL_NOTE, FULL, Tool, ToolError, register
from ..jobs.describe import ACTIVE, job_summary
from ..jobs.links import link_job
from .common import (
    NO_INPUTS,
    REVISION,
    check_fields,
    check_revision,
    inputs,
    public_error,
    require_admin,
    revision,
    sheet_hint,
)

STATUS_TOOL = "get_member_sheet_status"


def _config(*, lock=False):
    configs = MemberSheetSyncConfig.objects.select_for_update() if lock else MemberSheetSyncConfig.objects
    return configs.filter(is_enabled=True).first() or MemberSheetSyncConfig()


def _jobs():
    return BackgroundJob.objects.filter(kind=MEMBER_SHEET_JOB_KIND)


def _blocked(config, active) -> str:
    if not config.is_enabled:
        return "Member sheet sync is not enabled. An Admin turns it on in I2G Admin (Member Sheet Sync Configs)."
    if not config.google_sheet_id:
        return "No Google Sheet is configured for the member sync. An Admin sets it in I2G Admin."
    if active is not None:
        return f"A member sheet sync is already {active.get_status_display().lower()} (job {active.pk})."
    if not jobs_enabled():
        return "Background jobs are not enabled on this server, so the sync cannot be queued."
    return ""


def _state(config) -> dict:
    """The destination only: an Admin's approval can take a while, and members signing up meanwhile change what is
    written but not where. A running or queued sync blocks the call at execution, so a replay queues nothing."""
    return {"config": str(config.pk), "sheet": config.google_sheet_id, "worksheet": config.worksheet_gid}


def _status():
    config = _config()
    active = _jobs().filter(status__in=ACTIVE).order_by("created_at").first()
    members = get_user_model().objects.count()
    last_success = MemberSheetSyncLog.objects.filter(status=MemberSheetSyncLog.Status.SUCCESS).first()
    result = {
        "configured": config.is_configured,
        "enabled": config.is_enabled,
        "auto_sync": config.auto_sync_enabled,
        "sheet": sheet_hint(config.google_sheet_id),
        "worksheet_gid": config.worksheet_gid,
        "last_run_at": config.synced_at,
        "last_success_at": last_success.created_at if last_success else None,
        "last_rows_written": config.sync_count,
        "last_error": public_error(config.sync_error) or None,
        "latest_job": job_summary(_jobs().order_by("-created_at").first()),
        "impact": {
            "rows_to_write": members,
            "clears_worksheet": True,
            "summary": f"Clears the configured worksheet and rewrites it with a header row and {members} member "
            "rows (name, primary email and phone, organization, title, dates, active). Cannot be undone.",
        },
    }
    blocked = _blocked(config, active)
    return config, active, members, result, blocked


def member_sheet_status(ctx, arguments):
    check_fields(arguments, ())
    require_admin(ctx, MemberSheetSyncConfig, "view")
    config, active, members, result, blocked = _status()
    if blocked:
        result["blocked"] = blocked
    else:
        result["sync_arguments"] = {"revision": revision(ctx, "members", _state(config))}
    return result


def _checked(ctx, arguments, *, lock=False):
    """The config and member count for a sync that may run now: change permission, not blocked, same destination."""
    check_fields(arguments, {"revision"})
    model_admin, request = require_admin(ctx, MemberSheetSyncConfig, "change")
    if lock:
        _config(lock=True)  # one sync request at a time: the next one sees this one's job
    config, active, members, result, blocked = _status()
    if blocked:
        raise ToolError(f"Nothing was queued. {blocked}")
    require_admin(ctx, MemberSheetSyncConfig, "change", config)
    check_revision(arguments["revision"], revision(ctx, "members", _state(config)), STATUS_TOOL)
    return model_admin, request, config, members, result


def preview_member_sync(ctx, arguments):
    """What the Admin approves: the destination hint and how many rows replace the worksheet's contents."""
    _, _, config, members, result = _checked(ctx, arguments)
    return {
        "action": result["impact"]["summary"],
        "sheet": result["sheet"],
        "worksheet_gid": result["worksheet_gid"],
        "rows_to_write": members,
        "clears_worksheet": True,
        "last_run_at": result["last_run_at"],
        "last_error": result["last_error"],
    }


def sync_member_sheet(ctx, arguments):
    model_admin, request, config, members, _ = _checked(ctx, arguments, lock=True)
    job = enqueue_member_sheet_sync()
    link_job(ctx, job, McpJobLink.Action.QUEUED)
    note = f"Queued a full member Google Sheet rewrite ({members} rows) as job {job.pk}. Cannot be undone."
    model_admin.log_change(request, config, note)
    ctx.note_side_effect(note)
    return {
        "status": "queued",
        "job_id": str(job.pk),
        "rows_to_write": members,
        "next_step": "The worker clears and rewrites the sheet shortly. Check it with get_background_job_status.",
    }


register(
    Tool(
        name=STATUS_TOOL,
        title="Check the member Google Sheet sync",
        description="Read whether the member Google Sheet sync is configured, when it last ran and with how many rows, "
        "its latest job and error, and what a sync would write. Returns sync_arguments for sync_member_sheet. "
        "Changes nothing and returns no member data.",
        handler=member_sheet_status,
        input_schema=NO_INPUTS,
    ),
    Tool(
        name="sync_member_sheet",
        title="Rewrite the member Google Sheet",
        description="Queue a full rewrite of the configured member Google Sheet on the background worker: the "
        "worksheet is cleared and every member's row written again. Call with sync_arguments from "
        "get_member_sheet_status, after showing the user its impact. "
        "External changes cannot be undone." + APPROVAL_NOTE,
        approval_reason="Clears and rewrites the member Google Sheet with every member's contact row; this cannot "
        "be undone.",
        preview=preview_member_sync,
        access=FULL,
        requires_sheet_sync=True,
        side_effects="Clears and rewrites the configured member Google Sheet.",
        idempotent=False,
        handler=sync_member_sheet,
        input_schema=inputs(revision=REVISION),
    ),
)
