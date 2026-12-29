"""Sync an event's managed registration table. Never accept a client-supplied destination or mapping."""

from django.urls import reverse

from apps.event.admin.registration_sheet.form import configuration_fingerprint
from apps.event.models import Event, RegistrationSheetSyncConfig
from apps.event.services.registration_sheet_sync import schedule_registration_sync
from apps.mcp_server.models import McpJobLink

from ...oauth.urls import issuer
from ..core import APPROVAL_NOTE, FULL, Tool, ToolError, register
from ..jobs.describe import job_summary
from ..jobs.kinds import latest_registration_job
from ..jobs.links import link_job
from .common import (
    IDENTIFIER,
    REVISION,
    SHEET_JOBS_OFF,
    check_fields,
    check_revision,
    inputs,
    jobs_off,
    require_change,
    require_jobs,
    revision,
    target,
)

State = RegistrationSheetSyncConfig.State
CONFLICT_NOTICE = (
    "The previous sync was blocked. Review the worksheet with registration.sheet_preview and resolve conflicts "
    "before retrying. The worker will check the managed table again."
)


def _config(event, *, lock=False):
    configs = RegistrationSheetSyncConfig.objects
    if lock:
        configs = configs.select_for_update()
    return configs.filter(event=event).first() or RegistrationSheetSyncConfig(event=event)


def _revision(ctx, event, config):
    # Bind a new conflict to a fresh review. Ordinary registration saves can change the generation and scheduling
    # state while approval is pending, so those changes do not invalidate it.
    state = {
        "event": event.pk,
        "name": event.name,
        "settings": configuration_fingerprint(event, config),
        "sheet": event.registration_sheet_id,
        "gid": event.registration_sheet_gid,
    }
    if config.state == State.BLOCKED:
        state["conflict"] = {"attempted_at": config.last_attempt_at, "count": config.last_conflict_count}
    return revision(ctx, state)


def _connect_url(event) -> str:
    return issuer() + reverse("admin:event_event_sheet_sync", args=[event.pk])


def _blocked(event, config):
    if not event.registration_sheet_id:
        return (
            "Connect a registration sheet first. Use registration.sheet_settings or open Registration Google Sheet "
            "> Manage sync in I2G Admin."
        )
    if config.state == State.RUNNING:
        return "A sync is already running. Check status again later."
    if reason := jobs_off(SHEET_JOBS_OFF):
        return reason
    return None


def sheet_status(ctx, arguments):
    event, _, _ = target(ctx, arguments, Event, "event_id")
    config = _config(event)
    result = {
        "event_id": str(event.pk),
        "event": event.name,
        "connected": bool(event.registration_sheet_id),
        "sheet_suffix": event.registration_sheet_id[-6:],
        "worksheet_gid": event.registration_sheet_gid,
        "state": config.state,
        "mode": config.sync_mode,
        "last_success_at": config.last_success_at,
        "requested_generation": config.requested_generation,
        "completed_generation": config.completed_generation,
        "last_conflicts": config.last_conflict_count,
        # Its job_id is what get_background_job_status and retry_background_job take.
        "latest_job": job_summary(latest_registration_job(event)),
    }
    if reason := _blocked(event, config):
        result["blocked"] = reason
    else:
        result["sync_arguments"] = {"event_id": str(event.pk), "revision": _revision(ctx, event, config)}
    if config.state == State.BLOCKED:
        result["conflict_notice"] = CONFLICT_NOTICE
    if not event.registration_sheet_id:
        result["connect_url"] = _connect_url(event)
    return result


def preview_sync(ctx, arguments):
    """The approval preview: which event and destination the sync writes to, checked against the current state."""
    check_fields(arguments, {"event_id", "revision"})
    require_jobs(SHEET_JOBS_OFF)
    status = sheet_status(ctx, {"event_id": arguments["event_id"]})
    if reason := status.get("blocked"):
        raise ToolError(reason)
    check_revision(arguments["revision"], status["sync_arguments"]["revision"], "get_registration_sheet_status")
    require_change(ctx, Event, status["event_id"])
    preview = {
        "action": "Update the managed registration rows in this event's Google Sheet, including removing obsolete "
        "rows. External changes cannot be undone.",
        "event_id": status["event_id"],
        "event": status["event"],
        "sheet_suffix": status["sheet_suffix"],
        "worksheet_gid": status["worksheet_gid"],
        "mode": status["mode"],
        "last_conflicts": status["last_conflicts"],
    }
    if "conflict_notice" in status:
        preview["conflict_notice"] = status["conflict_notice"]
    return preview


def sync_sheet(ctx, arguments):
    event, model_admin, request = target(
        ctx, arguments, Event, "event_id", write=True, extra=("revision",), jobs_off=SHEET_JOBS_OFF
    )
    config = _config(event, lock=True)
    if reason := _blocked(event, config):
        raise ToolError(reason)
    check_revision(arguments["revision"], _revision(ctx, event, config), "get_registration_sheet_status")
    job = schedule_registration_sync(event, immediate=True)
    if job is not None:
        link_job(ctx, job, McpJobLink.Action.QUEUED)
    job_id = str(job.pk) if job is not None else None
    note = (
        f"Queued a managed registration sheet sync for event {event.pk} (job {job_id}). External changes cannot be "
        "undone."
    )
    model_admin.log_change(request, event, note)
    ctx.note_side_effect(note)
    return {
        "status": "queued",
        "event_id": str(event.pk),
        "job_id": job_id,
        "requested_generation": config.requested_generation + 1,
        "next_step": "The worker syncs the sheet shortly. Follow it with get_background_job_status (job_id), or "
        "get_registration_sheet_status.",
    }


register(
    Tool(
        name="get_registration_sheet_status",
        title="Check registration sheet sync",
        description="Read the saved event destination hint, sync progress, the latest sync job (latest_job) and sync "
        "arguments without contacting Google.",
        handler=sheet_status,
        input_schema=inputs(event_id=IDENTIFIER),
    ),
    Tool(
        name="sync_registration_sheet",
        title="Sync event registrations to Google Sheets",
        description="Update managed rows in the event's configured Google Sheet, including removing obsolete rows. "
        "Call with sync_arguments from get_registration_sheet_status. Cannot be undone." + APPROVAL_NOTE,
        approval_reason="Rewrites the managed rows of the event's Google Sheet; this cannot be undone.",
        access=FULL,
        requires_delivery=True,
        side_effects="Writes managed registration data to Google Sheets.",
        preview=preview_sync,
        handler=sync_sheet,
        input_schema=inputs(event_id=IDENTIFIER, revision=REVISION),
    ),
)
