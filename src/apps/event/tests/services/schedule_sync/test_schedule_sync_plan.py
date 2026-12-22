"""plan_schedule_sync: the schedule sync's parsing and matching as a dry run; and the sync's lock and cache timing."""

from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase

from apps.event.models import CurrentProject, CurrentProjectSchedule, EventScheduleSlot
from apps.event.services import sync_schedule
from apps.event.services.current_projects import CURRENT_PROJECTS_CACHE_KEY
from apps.event.services.schedule_sync_plan import plan_schedule_sync

TRACKS = [
    {"Track": 1, "Room": "Granite", "Class": "CAP"},
    {"Track": 2, "Room": "Cobalt", "Class": "CAP"},
    {"Track": "Award:", "Class": "CAP", "Winner": "101", "Topic": "Best"},
    {"Track": "x", "Class": ""},
]


def slot(track, order, team, title, cls="CAP"):
    return {"Track": track, "Order": order, "Class": cls, "Team#": team, "Project Title": title}


class SchedulePlanTests(TestCase):
    def setUp(self):
        cache.clear()
        self.config = CurrentProjectSchedule.objects.create(name="Spring", is_active=True)
        old = [slot(1, 1, "101", "Kiln"), slot(2, 1, "102", "Counter"), slot(1, 2, "103", "Drone")]
        sync_schedule(self.config, tracks_records=TRACKS[:2], projects_records=old)

    def plan(self, projects, tracks=TRACKS):
        return plan_schedule_sync(self.config, tracks, projects)

    def test_the_plan_counts_what_the_sync_changes_and_writes_nothing(self):
        projects = [
            slot(1, 1, "101", "Kiln v2"),
            slot(2, 1, "102", "Counter"),
            slot(2, 2, "104", "Sensor"),
            slot(2, 2, "104", "Sensor"),
            slot(3, 1, "105", "Lost track"),
            slot(1, 3, "999", "Break"),
            {"Track": "1", "Order": "abc", "Class": "CAP", "Team#": "9"},
        ]
        before = list(CurrentProject.objects.values_list("pk", "project_title"))
        plan = self.plan(projects)
        self.assertEqual(list(CurrentProject.objects.values_list("pk", "project_title")), before)
        self.assertEqual([fields["team_number"] for fields in plan.projects_created], ["104", "105"])
        self.assertEqual([(p.team_number, fields) for p, fields in plan.projects_updated], [("101", ["project_title"])])
        self.assertEqual([p.team_number for p in plan.projects_deleted], ["103"])
        self.assertEqual(plan.projects_unchanged, 1)
        self.assertEqual(plan.grand_winners, 1)
        self.assertEqual(plan.issues["skipped_track_rows"], 1)
        self.assertEqual(plan.issues["skipped_project_rows"], 1)
        self.assertEqual(plan.issues["repeated_team_rows"], 1)
        self.assertEqual(plan.issues["slots_without_track"], 1)
        self.assertEqual(plan.issues["duplicate_slots"], ["track 2 slot 2"])
        self.assertIn("slot order", plan.blocked)
        self.assertEqual((plan.slots_before, plan.slots_after), (3, 5))

    def test_layout_changes_and_an_empty_sheet(self):
        tracks = [{"Track": 1, "Room": "Moved", "Class": "CAP"}, {"Track": 3, "Room": "R", "Class": "CSE"}]
        plan = self.plan([slot(1, 1, "101", "Kiln"), slot(3, 1, "201", "App", cls="CSE")], tracks)
        self.assertEqual((plan.sections_added, plan.sections_removed), (["CSE"], []))
        self.assertEqual((plan.tracks_added, plan.tracks_changed), (["CSE track 3"], ["CAP track 1"]))
        self.assertEqual(plan.tracks_removed, ["CAP track 2"])
        self.assertEqual(plan.blocked, "")
        self.assertIn("no schedule tracks", self.plan([], []).blocked)
        repeated = [*TRACKS[:2], {"Track": 1, "Room": "Again", "Class": "CAP"}]
        self.assertEqual(self.plan([slot(1, 1, "101", "Kiln")], repeated).issues["duplicate_tracks"], ["CAP track 1"])

    def test_the_sync_locks_its_schedule_and_clears_the_cache_after_commit(self):
        cache.set(CURRENT_PROJECTS_CACHE_KEY, "stale")
        with (
            patch.object(
                CurrentProjectSchedule.objects,
                "select_for_update",
                wraps=CurrentProjectSchedule.objects.select_for_update,
            ) as lock,
            self.captureOnCommitCallbacks(execute=False) as callbacks,
        ):
            sync_schedule(self.config, tracks_records=TRACKS[:2], projects_records=[slot(1, 1, "101", "Kiln")])
            self.assertEqual(cache.get(CURRENT_PROJECTS_CACHE_KEY), "stale")
        lock.assert_called_once_with()
        for callback in callbacks:
            callback()
        self.assertIsNone(cache.get(CURRENT_PROJECTS_CACHE_KEY))
        self.assertEqual(EventScheduleSlot.objects.count(), 1)
