"""A dry run of one past-projects sync: what ``sync_past_projects`` would create, update and delete for these sheet
records, computed with the sync's own parsing and matching but writing nothing (no semester is created or
published, no project is saved)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from apps.projects.models import Project, Semester

from .hooks import YEAR_SEMESTER_RE
from .rows import _MUTABLE_PROJECT_FIELDS, _parse_records
from .runner import _diff_projects, _existing_sheet_projects
from .shared import PastProjectSyncStats


@dataclass
class PastProjectsPlan:
    rows_read: int = 0
    rows_skipped: int = 0
    importable: int = 0
    existing: int = 0
    to_create: list[Project] = field(default_factory=list)
    # (project as stored, names of the fields the sheet changes)
    to_update: list[tuple[Project, list[str]]] = field(default_factory=list)
    to_delete: list[Project] = field(default_factory=list)
    duplicate_existing: int = 0
    semesters_created: list[Semester] = field(default_factory=list)
    semesters_published: list[Semester] = field(default_factory=list)

    @property
    def unchanged(self) -> int:
        return self.importable - len(self.to_create) - len(self.to_update)


class _SemesterLookup:
    """The read-only stand-in for ``resolve_project_row``: the stored semester of a row's Year-Semester, or one
    unsaved Semester per new (year, season), noting which a sync would create or publish."""

    def __init__(self):
        self.stored = {(semester.year, semester.season): semester for semester in Semester.objects.all()}
        self.created: dict[tuple[int, int], Semester] = {}
        self.published: dict[Any, Semester] = {}

    def __call__(self, raw_row: dict, sheet_link) -> dict:
        match = YEAR_SEMESTER_RE.match(raw_row.pop("Year-Semester", "").strip())
        key = (int(match.group(1)), int(match.group(2)))
        semester = self.stored.get(key)
        if semester is None:
            semester = self.created.setdefault(key, Semester(year=key[0], season=key[1]))
        elif not semester.is_published:
            self.published[semester.pk] = semester
        raw_row["semester"] = semester
        return raw_row


def plan_past_projects_sync(records: list[dict[str, Any]]) -> PastProjectsPlan:
    """What syncing ``records`` would do now. Rows the sync skips (no title, a bad Year-Semester, a repeated
    Year-Semester + Class + Team#) are counted in ``rows_skipped``."""
    stats = PastProjectSyncStats(rows_read=len(records))
    lookup = _SemesterLookup()
    parsed, seen, _ = _parse_records(records, stats, lookup)
    existing_by_key, duplicate_ids = _existing_sheet_projects()
    before = {project.pk: _values(project) for project in existing_by_key.values()}
    to_create, to_update = _diff_projects(parsed, existing_by_key)
    stale = [project for key, project in existing_by_key.items() if key not in seen]
    duplicates = list(Project.objects.filter(pk__in=duplicate_ids).select_related("semester"))
    updates = []
    for project in to_update:  # _diff_projects applied the sheet's values in memory: put the stored ones back
        changed = [name for name, value in before[project.pk].items() if getattr(project, name) != value]
        for name in changed:
            setattr(project, name, before[project.pk][name])
        updates.append((project, changed))
    return PastProjectsPlan(
        rows_read=stats.rows_read,
        rows_skipped=stats.rows_skipped,
        importable=len(parsed),
        existing=len(existing_by_key) + len(duplicate_ids),
        to_create=to_create,
        to_update=updates,
        to_delete=stale + duplicates,
        duplicate_existing=len(duplicate_ids),
        semesters_created=list(lookup.created.values()),
        semesters_published=list(lookup.published.values()),
    )


def _values(project: Project) -> dict[str, Any]:
    return {name: getattr(project, name) for name in _MUTABLE_PROJECT_FIELDS}
