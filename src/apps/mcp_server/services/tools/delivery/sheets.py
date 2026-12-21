"""Sync an event's managed registration table. Never accept a client-supplied destination or mapping."""

from django.urls import reverse

from apps.event.admin.registration_sheet.form import configuration_fingerprint
from apps.event.models import Event, RegistrationSheetSyncConfig
from apps.event.services.registration_sheet_sync import schedule_registration_sync

from ...oauth.urls import issuer
from ..core import APPROVAL_NOTE, FULL, Tool, ToolError, register
from .common import (
    IDENTIFIER,
    REVISION,
    check_fields,
    check_revision,
    inputs,
    require_change,
    require_jobs,
    revision,
    target,
)

State = RegistrationSheetSyncConfig.State


def _config(event, *, lock=False):
    configs = RegistrationSheetSyncConfig.objects
    if lock:
        configs = configs.select_for_update()
    return configs.filter(event=event).first() or RegistrationSheetSyncConfig(event=event)


def _revision(ctx, event, config):
    # The destination and mapping only. The generation and state move with every registration save, so binding them
    # would refuse every sync of an event that is taking registrations; a running or blocked sync is refused
    # separately, and an Admin approval is claimed once by the call it approved (core.approvals.claim), so it cannot
    # be replayed.
    return revision(
        ctx,
        {
            "event": event.pk,
            "name": event.name,
            "settings": configuration_fingerprint(event, config),
            "sheet": event.registration_sheet_id,
            "gid": event.registration_sheet_gid,
        },
    )


def _connect_url(event) -> str:
    return issuer() + reverse("admin:event_event_sheet_sync", args=[event.pk])


def _blocked(event, config):
    if not event.registration_sheet_id:
        return (
            "Connect a registration sheet in I2G Admin first: open the event's page and use Registration Google Sheet "
            "> Manage sync. No MCP tool can connect one."
        )
    if config.state == State.BLOCKED:
        return "Resolve the sheet conflict in I2G Admin first."
    if config.state == State.RUNNING:
        return "A sync is already running. Check status again later."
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
    }
    if reason := _blocked(event, config):
        result["blocked"] = reason
    else:
        result["sync_arguments"] = {"event_id": str(event.pk), "revision": _revision(ctx, event, config)}
    if not event.registration_sheet_id:
        result["connect_url"] = _connect_url(event)
    return result


def preview_sync(ctx, arguments):
    """The approval preview: which event and destination the sync writes to, checked against the current state."""
    check_fields(arguments, {"event_id", "revision"})
    require_jobs()
    status = sheet_status(ctx, {"event_id": arguments["event_id"]})
    if reason := status.get("blocked"):
        raise ToolError(reason)
    check_revision(arguments["revision"], status["sync_arguments"]["revision"], "get_registration_sheet_status")
    require_change(ctx, Event, status["event_id"])
    return {
        "action": "Update the managed registration rows in this event's Google Sheet, including removing obsolete "
        "rows. External changes cannot be undone.",
        "event_id": status["event_id"],
        "event": status["event"],
        "sheet_suffix": status["sheet_suffix"],
        "worksheet_gid": status["worksheet_gid"],
        "mode": status["mode"],
        "last_conflicts": status["last_conflicts"],
    }


def sync_sheet(ctx, arguments):
    event, model_admin, request = target(ctx, arguments, Event, "event_id", write=True, extra=("revision",))
    config = _config(event, lock=True)
    if reason := _blocked(event, config):
        raise ToolError(reason)
    check_revision(arguments["revision"], _revision(ctx, event, config), "get_registration_sheet_status")
    schedule_registration_sync(event, immediate=True)
    note = f"Queued a managed registration sheet sync for event {event.pk}. External changes cannot be undone."
    model_admin.log_change(request, event, note)
    ctx.note_side_effect(note)
    return {"status": "queued", "event_id": str(event.pk), "requested_generation": config.requested_generation + 1}


register(
    Tool(
        name="get_registration_sheet_status",
        title="Check registration sheet sync",
        description="Read the saved event destination hint, sync progress and sync arguments without contacting Google.",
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
