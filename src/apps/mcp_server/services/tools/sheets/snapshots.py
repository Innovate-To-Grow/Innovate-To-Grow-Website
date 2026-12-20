"""Rollback snapshots of a sync's rows. A sync that touches more rows than an MCP snapshot keeps is still made, and the
call records why it cannot be rolled back."""

from apps.mcp_server.models import McpChange
from apps.projects.models import Project, Semester

from ...audit.snapshots import MAX_SNAPSHOT_ROWS, SnapshotTooLargeError

TOO_LARGE = (
    f"This sync touched more rows than an MCP rollback snapshot keeps ({MAX_SNAPSHOT_ROWS}), so no snapshot was kept "
    "and the call cannot be rolled back in I2G Admin. To undo it, fix the sheet and sync again."
)


def begin(ctx, model, rows, *, obj):
    """The pending change for ``rows`` as they are before the sync, or None when they are too many to keep."""
    try:
        return ctx.begin_change(
            McpChange.Operation.ACTION, model._meta.label, rows, object_pk=obj.pk, object_repr=str(obj)
        )
    except SnapshotTooLargeError:
        ctx.note_side_effect(TOO_LARGE)
        return None


def finish(ctx, pending, rows) -> bool:
    """Store the change with the rows as the sync left them (inside the call's transaction); whether it was kept."""
    if pending is None:
        return False
    try:
        ctx.finish_change(pending, rows)
    except SnapshotTooLargeError:
        ctx.note_side_effect(TOO_LARGE)
        return False
    return True


def _key(project) -> tuple:
    return project.semester.year, project.semester.season, project.class_code, project.team_number


def past_projects_after(plan) -> list:
    """The semesters and projects a past-projects sync left, parents first: what a rollback removes or puts back."""
    wanted = {_key(project) for project in plan.to_create} | {_key(project) for project, _ in plan.to_update}
    semesters = {(semester.year, semester.season) for semester in [*plan.semesters_created, *plan.semesters_published]}
    stored = Project.objects.filter(source=Project.Source.SHEET).select_related("semester").order_by("pk")
    return [
        *(semester for semester in Semester.objects.order_by("pk") if (semester.year, semester.season) in semesters),
        *(project for project in stored if _key(project) in wanted),
    ]
