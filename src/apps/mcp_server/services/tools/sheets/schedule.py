"""Preview and sync a project schedule using its own saved Google Sheet."""

from apps.event.models import (
    CurrentProject,
    CurrentProjectSchedule,
    EventAgendaItem,
    EventScheduleSection,
    EventScheduleSlot,
    EventScheduleTrack,
    ScheduleSyncLog,
)
from apps.event.services.schedule_sync import (
    ScheduleSyncError,
    fetch_schedule_sheet_records,
    record_sync_failure,
    sync_schedule,
)
from apps.event.services.schedule_sync_plan import plan_schedule_sync

from ..core import APPROVAL_NOTE, FULL, Tool, ToolError, register
from .common import (
    IDENTIFIER,
    REVISION,
    check_fields,
    check_optional,
    check_revision,
    digest,
    public_error,
    recent_read,
    require_admin,
    revision,
    rows_state,
    sheet_hint,
    uuid_arg,
)
from .reports import describe_schedule_plan

PREVIEW_TOOL = "preview_schedule_sync"
ROLLBACK = (
    "The sync runs in one database transaction, so a failure changes nothing. A finished sync cannot be rolled back "
    "in I2G Admin (current projects, sections, tracks and slots belong to the sync and cannot be added or deleted by "
    "hand); to undo it, restore the sheet (its version history keeps the old one) and preview and sync again."
)


def _revision(ctx, config, tracks, projects, *, selected=False) -> str:
    own = [config.pk, config.sheet_id, config.tracks_gid, config.projects_gid, config.is_active, config.last_synced_at]
    target = rows_state(
        CurrentProject.objects.filter(schedule=config),
        EventScheduleSection.objects.filter(config=config),
        EventScheduleTrack.objects.filter(section__config=config),
        EventScheduleSlot.objects.filter(track__section__config=config),
        EventAgendaItem.objects.filter(config=config),
    )
    return revision(
        ctx,
        "selected_schedule" if selected else "schedule",
        {"source": digest([tracks, projects]), "schedule": own, "rows": target},
    )


def _fetch(ctx, config, *, record=False):
    try:
        return fetch_schedule_sheet_records(config)
    except ScheduleSyncError as exc:
        if record:  # a sync that could not read its sheet is a failed sync, as in I2G Admin's own pull
            ctx.after_failure(lambda error=exc: record_sync_failure(config, error, ScheduleSyncLog.SyncType.MANUAL))
        raise ToolError(
            f"Could not read the schedule's Google Sheet ({public_error(exc)}). Check its sheet settings in I2G Admin "
            "and that the sheet is shared with the service account. Nothing was changed."
        ) from exc


def preview_schedule(ctx, arguments):
    check_optional(arguments, {"schedule_id"})
    require_admin(ctx, CurrentProjectSchedule, "view")
    selected = "schedule_id" in arguments
    config = _target(uuid_arg(arguments, "schedule_id"), selected=True) if selected else CurrentProjectSchedule.load()
    if config is None:
        raise ToolError("There is no active schedule. An Admin marks one active in I2G Admin.")
    require_admin(ctx, CurrentProjectSchedule, "view", config)
    source = ["schedule", config.pk, config.sheet_id, config.tracks_gid, config.projects_gid]
    tracks, projects = recent_read(source, lambda: _fetch(ctx, config))
    plan = plan_schedule_sync(config, tracks, projects)
    result = {
        "schedule": {
            "schedule_id": str(config.pk),
            "name": config.name or str(config),
            "sheet": sheet_hint(config.sheet_id),
            "last_synced_at": config.last_synced_at,
            "last_error": public_error(config.sync_error) or None,
        },
        **describe_schedule_plan(plan),
        "rollback": ROLLBACK,
    }
    if plan.blocked:
        result["blocked"] = plan.blocked
    else:
        result["sync_arguments"] = {
            "schedule_id": str(config.pk),
            "revision": _revision(ctx, config, tracks, projects, selected=selected),
        }
        if selected:
            result["sync_arguments"]["selected_schedule"] = True
    return result


def _target(pk, *, selected=False, lock=False):
    schedules = CurrentProjectSchedule.objects.select_for_update() if lock else CurrentProjectSchedule.objects
    config = schedules.filter(pk=pk).first()
    if config is None or (not selected and not config.is_active):
        target = "an available schedule" if selected else "the active schedule"
        raise ToolError(f"That is not {target} any more. Run {PREVIEW_TOOL} again.")
    return config


def _checked(ctx, arguments, *, sync=False):
    selected = arguments.get("selected_schedule", False)
    check_fields(arguments, {"schedule_id", "revision"} | ({"selected_schedule"} if selected else set()))
    require_admin(ctx, CurrentProjectSchedule, "change")
    pk = uuid_arg(arguments, "schedule_id")
    config = _target(pk, selected=selected)
    require_admin(ctx, CurrentProjectSchedule, "change", config)
    tracks, projects = _fetch(ctx, config, record=sync)  # Read Google before taking the row lock.
    config = _target(pk, selected=selected, lock=sync)
    model_admin, request = require_admin(ctx, CurrentProjectSchedule, "change", config)
    plan = plan_schedule_sync(config, tracks, projects)
    if plan.blocked:
        raise ToolError(f"Nothing was changed. {plan.blocked}")
    check_revision(arguments["revision"], _revision(ctx, config, tracks, projects, selected=selected), PREVIEW_TOOL)
    return model_admin, request, config, tracks, projects, plan


def preview_sync(ctx, arguments):
    """What the Admin approves: the schedule, the sheet hint and the counted changes, checked against the sheet now."""
    _, _, config, _, _, plan = _checked(ctx, arguments)
    return {
        "action": "Rebuild the selected project schedule from its Google Sheet. " + ROLLBACK,
        "schedule": config.name or str(config),
        "sheet": sheet_hint(config.sheet_id),
        **describe_schedule_plan(plan),
    }


def sync_project_schedule(ctx, arguments):
    model_admin, request, config, tracks, projects, plan = _checked(ctx, arguments, sync=True)
    try:
        stats = sync_schedule(config, tracks_records=tracks, projects_records=projects, sync_type="manual")
    except ScheduleSyncError as exc:
        ctx.after_failure(lambda error=exc: record_sync_failure(config, error, ScheduleSyncLog.SyncType.MANUAL))
        raise ToolError(f"The sync failed and changed nothing: {public_error(exc)}") from exc
    ctx.note_side_effect(f"Rebuilt schedule {config.pk} from its Google Sheet. {ROLLBACK}")
    model_admin.log_change(request, config, f"Synced from Google Sheets over MCP: {stats.summary()}")
    return {
        "status": "synced",
        "schedule_id": str(config.pk),
        "summary": stats.summary(),
        "projects": {"created": len(plan.projects_created), "updated": len(plan.projects_updated)},
        "projects_deleted": len(plan.projects_deleted),
        "rollback": ROLLBACK,
    }


register(
    Tool(
        name=PREVIEW_TOOL,
        title="Preview the project schedule sync",
        description="Read the active schedule or an explicitly selected schedule's Google Sheet: projects created, "
        "updated and deleted, sections, tracks and slots, plus rows it skips, duplicates and conflicts. Writes "
        "nothing. Returns sync_arguments for sync_project_schedule.",
        handler=preview_schedule,
        input_schema={"properties": {"schedule_id": IDENTIFIER}},
        open_world=True,
    ),
    Tool(
        name="sync_project_schedule",
        title="Sync the project schedule from Google Sheets",
        description="Rebuild the previewed schedule from its Google Sheet (projects updated, created or deleted; "
        "sections, tracks and slots replaced). Call with sync_arguments from preview_schedule_sync after showing "
        "the user the preview; the server re-reads the sheet and refuses if it or the schedule changed. Cannot be "
        "undone by MCP rollback: to undo it, restore the sheet and sync again." + APPROVAL_NOTE,
        approval_reason="Rebuilds the previewed project schedule from its Google Sheet, deleting projects the sheet no "
        "longer lists; it cannot be rolled back.",
        preview=preview_sync,
        access=FULL,
        requires_sheet_sync=True,
        open_world=True,
        idempotent=False,
        handler=sync_project_schedule,
        input_schema={
            "properties": {
                "schedule_id": IDENTIFIER,
                "revision": REVISION,
                "selected_schedule": {"const": True, "description": "Copy from the preview if it is present."},
            },
            "required": ["schedule_id", "revision"],
        },
    ),
)
