"""Sync plans as the previews show them: counts first, then a capped list of the existing records a sync changes or
deletes (ids and titles only; a schedule project the sync rewrites shows its current and its new title), and the
warnings a person should read before approving."""

LISTED = 20
LARGE_DELETE_SHARE = 0.25


def _project(project, changed=None) -> dict:
    entry = {"id": str(project.pk), "team": project.team_number, "title": project.project_title[:120]}
    if changed is not None:
        entry["fields"] = changed
    return entry


def _rewritten(plan, project, changed) -> dict:
    """A scheduled project the sync rewrites: the stored title it overwrites beside the sheet's."""
    new_title = str(plan.incoming_titles.get(project.pk, project.project_title) or "")
    return {
        "id": str(project.pk),
        "team": project.team_number,
        "current_title": project.project_title[:120],
        "new_title": new_title[:120],
        "fields": changed,
    }


def _capped(items) -> dict:
    return {"count": len(items), "listed": items[:LISTED]}


def _large_delete(deleted: int, existing: int) -> bool:
    return deleted > 5 and existing > 0 and deleted / existing >= LARGE_DELETE_SHARE


def describe_schedule_plan(plan) -> dict:
    existing = len(plan.projects_updated) + plan.projects_unchanged + len(plan.projects_deleted)
    warnings = []
    if _large_delete(len(plan.projects_deleted), existing):
        warnings.append(f"Deletes {len(plan.projects_deleted)} of {existing} current projects.")
    if plan.issues["unmatched_slots"] or plan.issues["slots_without_track"]:
        warnings.append("Some slots name a team or track the sheet does not define; they show without a project.")
    return {
        "source": {"track_rows": plan.tracks_rows, "project_rows": plan.project_rows, "awards": plan.grand_winners},
        "changes": {
            "projects": {
                "created": len(plan.projects_created),
                "updated": len(plan.projects_updated),
                "deleted": len(plan.projects_deleted),
                "unchanged": plan.projects_unchanged,
            },
            "sections": {"added": plan.sections_added, "removed": plan.sections_removed},
            "tracks": {
                "added": _capped(plan.tracks_added),
                "changed": _capped(plan.tracks_changed),
                "removed": _capped(plan.tracks_removed),
            },
            "slots": {"before": plan.slots_before, "after": plan.slots_after, "replaced": True},
        },
        "issues": plan.issues,
        "affected": {
            "projects_deleted": _capped([_project(project) for project in plan.projects_deleted]),
            "projects_updated": _capped(
                [_rewritten(plan, project, changed) for project, changed in plan.projects_updated]
            ),
        },
        "warnings": warnings,
    }


def _semester(semester) -> str:
    return f"{semester.year}-{semester.season} {semester.get_season_display()}"


def describe_past_projects_plan(plan) -> dict:
    warnings = []
    if _large_delete(len(plan.to_delete), plan.existing):
        warnings.append(f"Deletes {len(plan.to_delete)} of {plan.existing} sheet-synced past projects.")
    if plan.duplicate_existing:
        warnings.append(f"{plan.duplicate_existing} stored projects repeat another's key; the sync deletes them.")
    return {
        "source": {"rows_read": plan.rows_read, "importable": plan.importable},
        "changes": {
            "projects": {
                "created": len(plan.to_create),
                "updated": len(plan.to_update),
                "deleted": len(plan.to_delete),
                "unchanged": plan.unchanged,
            },
            "semesters_created": [_semester(semester) for semester in plan.semesters_created],
            "semesters_published": [_semester(semester) for semester in plan.semesters_published],
            "manual_projects": "untouched",
        },
        "issues": {"skipped_rows": plan.rows_skipped, "duplicate_stored_projects": plan.duplicate_existing},
        "affected": {
            "projects_deleted": _capped([_project(project) for project in plan.to_delete]),
            "projects_updated": _capped([_project(project, changed) for project, changed in plan.to_update]),
        },
        "warnings": warnings,
    }
