"""What ``sync_schedule`` would do to one schedule for these sheet records, and what in them it cannot import.

It runs the sync's own parsing (``build_track_rows`` / ``build_slot_rows``) and project matching
(``_match_stored_projects``), so the plan and the sync cannot disagree about which stored project a team updates.
Nothing is written: no project is saved, no section, track or slot is created.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from apps.event.models import (
    CurrentProject,
    CurrentProjectSchedule,
    EventScheduleSection,
    EventScheduleSlot,
    EventScheduleTrack,
)
from apps.event.services.schedule_sync.parsing import (
    build_grand_winners,
    build_slot_rows,
    build_track_rows,
    get_record_value,
    normalize_record,
    normalize_section_code,
)
from apps.event.services.schedule_sync.projects import (
    _match_stored_projects,
    _project_fields,
    _team_key,
    _team_slots,
    _unique_titles,
)

TRACK_FIELDS = ("label", "room", "zoom_link", "topic", "winner")


@dataclass
class ScheduleSyncPlan:
    tracks_rows: int = 0
    project_rows: int = 0
    tracks: int = 0
    slots: int = 0
    grand_winners: int = 0
    projects_created: list[dict[str, Any]] = field(default_factory=list)
    # (project as stored, names of the fields the sheet changes)
    projects_updated: list[tuple[CurrentProject, list[str]]] = field(default_factory=list)
    # The title the sheet gives each updated project, by pk (the stored one is what the sync overwrites).
    incoming_titles: dict[Any, str] = field(default_factory=dict)
    projects_deleted: list[CurrentProject] = field(default_factory=list)
    projects_unchanged: int = 0
    sections_added: list[str] = field(default_factory=list)
    sections_removed: list[str] = field(default_factory=list)
    tracks_added: list[str] = field(default_factory=list)
    tracks_changed: list[str] = field(default_factory=list)
    tracks_removed: list[str] = field(default_factory=list)
    slots_before: int = 0
    slots_after: int = 0
    issues: dict[str, Any] = field(default_factory=dict)
    blocked: str = ""


def plan_schedule_sync(
    config: CurrentProjectSchedule, tracks_records: list[dict[str, Any]], projects_records: list[dict[str, Any]]
) -> ScheduleSyncPlan:
    parsed_tracks = build_track_rows(tracks_records)
    parsed_slots = build_slot_rows(projects_records)
    plan = ScheduleSyncPlan(
        tracks_rows=len(tracks_records),
        project_rows=len(projects_records),
        tracks=len(parsed_tracks),
        slots=len(parsed_slots),
        grand_winners=len(build_grand_winners(tracks_records)),
    )
    _plan_projects(plan, config, parsed_slots)
    _plan_layout(plan, config, parsed_tracks, parsed_slots)
    _plan_issues(plan, tracks_records, parsed_tracks, parsed_slots)
    if not parsed_tracks or not parsed_slots:
        plan.blocked = "The sheet has no schedule tracks or no slots; the sync would refuse it."
    elif plan.issues["duplicate_tracks"] or plan.issues["duplicate_slots"]:
        plan.blocked = "The sheet repeats a track number in a class or a slot order in a track; fix the sheet first."
    return plan


def _plan_projects(plan: ScheduleSyncPlan, config, parsed_slots) -> None:
    rows = [_project_fields(slot) for slot in _team_slots(parsed_slots)]
    teams: dict[tuple[str, str], dict[str, Any]] = {}
    final: dict[tuple[str, str], dict[str, Any]] = {}
    for fields in rows:
        teams.setdefault(_team_key(fields), fields)
        final[_team_key(fields)] = fields  # every row of a team saves it: the last one wins
    matched = _match_stored_projects(config, teams, _unique_titles(rows))
    claimed = {project.pk for project in matched.values()}
    for key, fields in final.items():
        project = matched.get(key)
        if project is None:
            plan.projects_created.append(fields)
            continue
        changed = [name for name, value in fields.items() if getattr(project, name) != value]
        if changed:
            plan.projects_updated.append((project, changed))
            plan.incoming_titles[project.pk] = fields.get("project_title", project.project_title)
        else:
            plan.projects_unchanged += 1
    stored = CurrentProject.objects.filter(schedule=config).order_by("class_code", "team_number", "pk")
    plan.projects_deleted = [project for project in stored if project.pk not in claimed]
    plan.issues["repeated_team_rows"] = len(rows) - len(final)


def _plan_layout(plan: ScheduleSyncPlan, config, parsed_tracks, parsed_slots) -> None:
    new_codes = {track["section_code"] for track in parsed_tracks} | {s["class_code"] for s in parsed_slots}
    new_codes.discard("")
    old_codes = set(EventScheduleSection.objects.filter(config=config).values_list("code", flat=True))
    plan.sections_added = sorted(new_codes - old_codes)
    plan.sections_removed = sorted(old_codes - new_codes)

    stored = {
        (track.section.code, track.track_number): track
        for track in EventScheduleTrack.objects.filter(section__config=config).select_related("section")
    }
    new = {(track["section_code"], track["track_number"]): track for track in parsed_tracks}
    for key, track in sorted(new.items()):
        name = f"{key[0]} track {key[1]}"
        if key not in stored:
            plan.tracks_added.append(name)
        elif any(getattr(stored[key], attr) != track[attr] for attr in TRACK_FIELDS):
            plan.tracks_changed.append(name)
    plan.tracks_removed = [f"{code} track {number}" for code, number in sorted(set(stored) - set(new))]

    plan.slots_before = EventScheduleSlot.objects.filter(track__section__config=config).count()
    numbers = {track["track_number"] for track in parsed_tracks}
    plan.slots_after = sum(1 for slot in parsed_slots if slot["is_presenting"] and slot["track_number"] in numbers)


def _plan_issues(plan: ScheduleSyncPlan, tracks_records, parsed_tracks, parsed_slots) -> None:
    awards = sum(
        1 for record in tracks_records if get_record_value(normalize_record(record), ["Track"]).lower() == "award:"
    )
    track_keys = Counter((track["section_code"], track["track_number"]) for track in parsed_tracks)
    numbers = {track["track_number"] for track in parsed_tracks}
    presenting = [slot for slot in parsed_slots if slot["is_presenting"]]
    slot_keys = Counter(
        (slot["track_number"], slot["slot_order"]) for slot in presenting if slot["track_number"] in numbers
    )
    teams = {
        (normalize_section_code(slot["class_code"]), slot["team_number"].strip().upper())
        for slot in _team_slots(parsed_slots)
        if slot["is_presenting"]
    }
    plan.issues.update(
        skipped_track_rows=max(0, len(tracks_records) - len(parsed_tracks) - awards),
        skipped_project_rows=max(0, plan.project_rows - len(parsed_slots)),
        duplicate_tracks=[f"{code} track {number}" for (code, number), n in sorted(track_keys.items()) if n > 1],
        track_numbers_in_several_classes=sorted(
            number for number, n in Counter(number for _, number in track_keys).items() if n > 1
        ),
        duplicate_slots=[f"track {track} slot {order}" for (track, order), n in sorted(slot_keys.items()) if n > 1],
        slots_without_track=sum(1 for slot in presenting if slot["track_number"] not in numbers),
        unmatched_slots=sum(
            1
            for slot in presenting
            if not slot["is_break"]
            and slot["track_number"] in numbers
            and (slot["class_code"], slot["team_number"].upper()) not in teams
        ),
    )
