"""Past projects from the Project Resources Google Sheet: a preview of what a sync would change, and the sync itself
through the existing ``sync_past_projects`` (its matching on Year-Semester + Class + Team#, transaction, sync log and
cache invalidation). Manual and CSV projects are never touched. The sheet is the active config's saved one."""

from apps.projects.models import PastProjectsSheetConfig, PastProjectSyncLog, Project, Semester
from apps.projects.services.sheet_sync import (
    SheetSyncError,
    fetch_past_project_records,
    plan_past_projects_sync,
    record_sync_failure,
    sync_past_projects,
)

from ..core import APPROVAL_NOTE, FULL, Tool, ToolError, register
from . import snapshots
from .common import (
    IDENTIFIER,
    NO_INPUTS,
    REVISION,
    check_fields,
    check_revision,
    digest,
    inputs,
    public_error,
    recent_read,
    require_admin,
    revision,
    rows_state,
    sheet_hint,
    uuid_arg,
)
from .reports import describe_past_projects_plan

PREVIEW_TOOL = "preview_past_projects_sync"
MANUAL = PastProjectSyncLog.SyncType.MANUAL
ROLLBACK = (
    "The sync is one database transaction. The projects and semesters it creates, updates or deletes are "
    "snapshotted, so an Admin can roll the call back in I2G Admin while nothing changed them since (the sync log and "
    "the config's last-sync time stay as they are)."
)


def _revision(ctx, config, records) -> str:
    own = [config.pk, config.sheet_id, config.worksheet_name, config.is_active, config.last_synced_at]
    target = rows_state(Project.objects.filter(source=Project.Source.SHEET), Semester.objects.all())
    return revision(ctx, "past_projects", {"source": digest(records), "config": own, "rows": target})


def _fetch(ctx, config, *, record=False):
    try:
        return fetch_past_project_records()
    except SheetSyncError as exc:
        if record:  # a sync that could not read its sheet is a failed sync, as in I2G Admin's own pull
            ctx.after_failure(lambda error=exc: record_sync_failure(config, error, MANUAL))
        raise ToolError(
            f"Could not read the past-projects Google Sheet ({public_error(exc)}). Check the Project Resources "
            "settings in I2G Admin and that the sheet is shared with the service account. Nothing was changed."
        ) from exc


def _blocked(plan) -> str:
    if not plan.importable:
        return "The sheet has no importable past-project rows; the sync would refuse it."
    return ""


def preview_past_projects(ctx, arguments):
    check_fields(arguments, ())
    require_admin(ctx, PastProjectsSheetConfig, "view")
    config = PastProjectsSheetConfig.load()
    if config is None:
        raise ToolError("No Project Resources sheet is active. An Admin configures one in I2G Admin.")
    require_admin(ctx, PastProjectsSheetConfig, "view", config)
    source = ["past_projects", config.pk, config.sheet_id, config.worksheet_name]
    records = recent_read(source, lambda: _fetch(ctx, config))
    plan = plan_past_projects_sync(records)
    result = {
        "config": {
            "config_id": str(config.pk),
            "name": str(config),
            "sheet": sheet_hint(config.sheet_id),
            "worksheet": config.worksheet_name,
            "last_synced_at": config.last_synced_at,
            "last_error": public_error(config.sync_error) or None,
        },
        **describe_past_projects_plan(plan),
        "rollback": ROLLBACK,
    }
    if blocked := _blocked(plan):
        result["blocked"] = blocked
    else:
        result["sync_arguments"] = {"config_id": str(config.pk), "revision": _revision(ctx, config, records)}
    return result


def _active(pk, *, lock=False):
    configs = PastProjectsSheetConfig.objects.select_for_update() if lock else PastProjectsSheetConfig.objects
    config = configs.filter(pk=pk, is_active=True).first()
    if config is None:
        raise ToolError(f"That is not the active Project Resources config any more. Run {PREVIEW_TOOL} again.")
    return config


def _checked(ctx, arguments, *, sync=False):
    """The config, sheet records and plan for a sync that may run now. The sheet is read before the config row is
    locked, so a slow Google read never holds the lock; the revision is checked under it."""
    check_fields(arguments, {"config_id", "revision"})
    require_admin(ctx, PastProjectsSheetConfig, "change")
    for model, permissions in ((Project, ("add", "change", "delete")), (Semester, ("add", "change"))):
        for permission in permissions:
            require_admin(ctx, model, permission)
    pk = uuid_arg(arguments, "config_id")
    records = _fetch(ctx, _active(pk), record=sync)
    config = _active(pk, lock=sync)
    model_admin, request = require_admin(ctx, PastProjectsSheetConfig, "change", config)
    plan = plan_past_projects_sync(records)
    if blocked := _blocked(plan):
        raise ToolError(f"Nothing was changed. {blocked}")
    check_revision(arguments["revision"], _revision(ctx, config, records), PREVIEW_TOOL)
    return model_admin, request, config, records, plan


def preview_sync(ctx, arguments):
    """What the Admin approves: the sheet hint and the counted changes, checked against the sheet now."""
    _, _, config, _, plan = _checked(ctx, arguments)
    return {
        "action": "Create, update and delete sheet-synced past projects to match the Project Resources sheet.",
        "sheet": sheet_hint(config.sheet_id),
        "worksheet": config.worksheet_name,
        **describe_past_projects_plan(plan),
        "rollback": ROLLBACK,
    }


def sync_past_projects_tool(ctx, arguments):
    model_admin, request, config, records, plan = _checked(ctx, arguments, sync=True)
    changed = [project.pk for project, _ in plan.to_update] + [project.pk for project in plan.to_delete]
    before = [
        *Semester.objects.filter(pk__in=[semester.pk for semester in plan.semesters_published]).order_by("pk"),
        *Project.objects.filter(pk__in=changed).order_by("pk"),
    ]
    pending = snapshots.begin(ctx, PastProjectsSheetConfig, before, obj=config)
    try:
        stats = sync_past_projects(config, records=records, sync_type=MANUAL)
    except SheetSyncError as exc:
        ctx.after_failure(lambda error=exc: record_sync_failure(config, error, MANUAL))
        raise ToolError(f"The sync failed and changed nothing: {public_error(exc)}") from exc
    kept = snapshots.finish(ctx, pending, snapshots.past_projects_after(plan))
    if kept:
        ctx.mark_partial()  # the rollback restores the projects and semesters, not the sync log
    summary = (
        f"{stats.projects_created} created, {stats.projects_updated} updated, {stats.projects_deleted} deleted; "
        f"{stats.rows_skipped} of {stats.rows_read} rows skipped."
    )
    model_admin.log_change(request, config, f"Synced past projects from Google Sheets over MCP: {summary}")
    return {
        "status": "synced",
        "config_id": str(config.pk),
        "summary": summary,
        "semesters_touched": stats.semesters_touched,
        "rollback": ROLLBACK if kept else snapshots.TOO_LARGE,
    }


register(
    Tool(
        name=PREVIEW_TOOL,
        title="Preview the past projects sync",
        description="Read the Project Resources Google Sheet and report what a sync would change in the sheet-synced "
        "past projects: created, updated and deleted projects, new or republished semesters, skipped and duplicate "
        "rows, and large deletions. Writes nothing. Returns sync_arguments for sync_past_projects.",
        handler=preview_past_projects,
        input_schema=NO_INPUTS,
        open_world=True,
    ),
    Tool(
        name="sync_past_projects",
        title="Sync past projects from Google Sheets",
        description="Create, update and delete the sheet-synced past projects to match the Project Resources Google "
        "Sheet (manual projects are untouched). Call with sync_arguments from preview_past_projects_sync after "
        "showing the user the preview; the server re-reads the sheet and refuses if it or the projects changed. Usually can be rolled back in I2G Admin (not when it touches "
        "more rows than a rollback snapshot keeps)." + APPROVAL_NOTE,
        approval_reason="Creates, updates and deletes sheet-synced past projects to match the Google Sheet.",
        preview=preview_sync,
        access=FULL,
        requires_sheet_sync=True,
        open_world=True,
        idempotent=False,
        handler=sync_past_projects_tool,
        input_schema=inputs(config_id=IDENTIFIER, revision=REVISION),
    ),
)
