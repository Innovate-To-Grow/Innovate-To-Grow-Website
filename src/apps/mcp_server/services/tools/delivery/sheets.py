"""Sync an event's managed registration table. Never accept a client-supplied destination or mapping."""

from apps.event.admin.registration_sheet.form import configuration_fingerprint
from apps.event.models import Event, RegistrationSheetSyncConfig
from apps.event.services.registration_sheet_sync import schedule_registration_sync

from ..core import FULL, Tool, ToolError, register
from .common import IDENTIFIER, REVISION, check_revision, inputs, revision, target

State = RegistrationSheetSyncConfig.State


def _config(event, *, lock=False):
    configs = RegistrationSheetSyncConfig.objects
    if lock:
        configs = configs.select_for_update()
    return configs.filter(event=event).first() or RegistrationSheetSyncConfig(event=event)


def _revision(ctx, event, config):
    return revision(
        ctx,
        {
            "event": event.pk,
            "name": event.name,
            "settings": configuration_fingerprint(event, config),
            "generation": config.requested_generation,
            "state": config.state,
        },
    )


def _blocked(event, config):
    if not event.registration_sheet_id:
        return "Connect a registration sheet in I2G Admin first."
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
    return result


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
        description="Request client approval to update managed rows in the event's configured Google Sheet, including "
        "removing obsolete rows. Use sync_arguments from get_registration_sheet_status. Cannot be undone.",
        access=FULL,
        requires_delivery=True,
        side_effects="Writes managed registration data to Google Sheets.",
        handler=sync_sheet,
        input_schema=inputs(event_id=IDENTIFIER, revision=REVISION),
    ),
)
