"""preview_schedule_sync and sync_project_schedule: a preview that writes nothing, a sync bound to it, and rollback."""

from unittest.mock import patch

from django.contrib.admin.models import LogEntry

from apps.event.models import CurrentProject, CurrentProjectSchedule, EventScheduleSlot, ScheduleSyncLog
from apps.event.services import sync_schedule
from apps.mcp_server.models import McpCallLog, McpChange

from .support import SHEET_ID, SheetCase

TRACKS = [{"Track": 1, "Room": "Granite", "Class": "CAP"}, {"Track": 2, "Room": "Cobalt", "Class": "CAP"}]


def slot(track, order, team, title):
    return {"Track": track, "Order": order, "Class": "CAP", "Team#": team, "Project Title": title}


OLD = [slot(1, 1, "101", "Solar Kiln"), slot(2, 1, "102", "Seed Counter"), slot(1, 2, "103", "Old Drone")]
NEW = [slot(1, 1, "101", "Solar Kiln v2"), slot(2, 1, "102", "Seed Counter"), slot(2, 2, "104", "Water Sensor")]


class ScheduleSyncTests(SheetCase):
    def setUp(self):
        super().setUp()
        self.schedule = CurrentProjectSchedule.objects.create(
            name="2026 Spring", is_active=True, sheet_id=SHEET_ID, tracks_gid=11, projects_gid=22
        )
        sync_schedule(self.schedule, tracks_records=TRACKS, projects_records=OLD)
        self.sheets.tabs = {11: TRACKS, 22: NEW}

    def preview(self):
        return self.ok("preview_schedule_sync")

    def state(self):
        return sorted(
            CurrentProject.objects.values_list("team_number", "project_title")
        ), ScheduleSyncLog.objects.count()

    def test_preview_reports_the_changes_and_writes_nothing(self):
        before = self.state()
        stored_title = CurrentProject.objects.get(team_number="101").project_title
        preview = self.preview()
        self.assertEqual(self.state(), before)
        self.assertEqual(preview["changes"]["projects"], {"created": 1, "updated": 1, "deleted": 1, "unchanged": 1})
        self.assertEqual(preview["affected"]["projects_deleted"]["listed"][0]["title"], "Old Drone")
        updated = preview["affected"]["projects_updated"]["listed"][0]
        self.assertEqual(updated["fields"], ["project_title"])
        # The title the sync overwrites and the one the sheet gives (R2-F-15c).
        self.assertEqual((updated["current_title"], updated["new_title"]), (stored_title, "Solar Kiln v2"))
        self.assertNotIn("title", updated)
        self.assertEqual(preview["changes"]["slots"], {"before": 3, "after": 3, "replaced": True})
        self.assertEqual(preview["schedule"]["sheet"], "…heet")
        self.assert_no_secret(preview, self.last_call("preview_schedule_sync").result_summary)
        self.assertEqual(self.last_call("preview_schedule_sync").reversibility, McpCallLog.Reversibility.NONE)

    def test_sync_applies_the_preview_logs_it_and_says_how_to_undo_it(self):
        kiln = CurrentProject.objects.get(team_number="101")
        preview, result = self.approved("sync_project_schedule", self.preview()["sync_arguments"])
        self.assertEqual(preview["changes"]["projects"]["deleted"], 1)
        self.assertIn("cannot be rolled back", preview["action"])
        self.assertEqual(result["status"], "synced")
        self.assertEqual(result["projects_deleted"], 1)
        kiln.refresh_from_db()
        self.assertEqual(kiln.project_title, "Solar Kiln v2")  # matched by Team#: the id survives
        self.assertFalse(CurrentProject.objects.filter(team_number="103").exists())
        self.assertEqual(ScheduleSyncLog.objects.filter(status="success").count(), 2)  # setUp's sync and this one
        self.assertTrue(LogEntry.objects.filter(object_id=str(self.schedule.pk), user=self.admin).exists())
        self.assertEqual(EventScheduleSlot.objects.count(), 3)
        call = self.last_call("sync_project_schedule")
        self.assertEqual(call.reversibility, McpCallLog.Reversibility.IRREVERSIBLE)
        self.assertIn("restore the sheet", call.side_effects)
        self.assertFalse(McpChange.objects.filter(call=call).exists())
        self.assertFalse(call.can_roll_back)

    def test_a_replayed_or_stale_revision_changes_nothing(self):
        arguments = self.preview()["sync_arguments"]
        self.approved("sync_project_schedule", arguments)
        self.assertIn("changed since", self.fails("sync_project_schedule", arguments))

        arguments = self.preview()["sync_arguments"]
        self.sheets.tabs[22] = [*NEW, slot(1, 3, "105", "Late Entry")]
        before = self.state()
        self.assertIn("changed since", self.fails("sync_project_schedule", arguments))
        self.assertEqual(self.state(), before)

        arguments = self.preview()["sync_arguments"]
        CurrentProject.objects.filter(team_number="101").update(team_name="Edited in Admin")
        self.assertIn("changed since", self.fails("sync_project_schedule", arguments))
        self.assertIn("changed since", self.fails("sync_project_schedule", {**arguments, "revision": "forged"}))

    def test_a_revision_is_bound_to_its_connection(self):
        from apps.mcp_server.tests.helpers import McpTestClient, make_connection, make_token

        arguments = self.preview()["sync_arguments"]
        other = make_connection(self.admin, allow_sheet_sync=True)
        data, is_error = McpTestClient(make_token(other)).call_json("sync_project_schedule", arguments)
        self.assertTrue(is_error)
        self.assertIn("changed since", data)

    def test_duplicate_slots_block_the_sync(self):
        self.sheets.tabs[22] = [*NEW, slot(1, 1, "106", "Clash")]
        preview = self.preview()
        self.assertIn("slot order", preview["blocked"])
        self.assertEqual(preview["issues"]["duplicate_slots"], ["track 1 slot 1"])
        self.assertNotIn("sync_arguments", preview)

    def test_google_errors_are_reported_without_ids(self):
        self.sheets.error = RuntimeError(f"APIError 403 for https://sheets.googleapis.com/v4/{SHEET_ID} bot@x.iam.com")
        message = self.fails("preview_schedule_sync")
        self.assertIn("Could not read", message)
        self.assertIn("[link]", message)
        self.assert_no_secret(message, self.last_call("preview_schedule_sync").error_message)
        self.assertNotIn("bot@x.iam.com", message)

    def test_a_failed_sync_rolls_back_and_keeps_its_failure_log(self):
        arguments = self.preview()["sync_arguments"]
        before = self.state()[0]
        with patch("apps.event.services.schedule_sync.runner.create_slots", side_effect=RuntimeError("boom")):
            message = self.approved_fails("sync_project_schedule", arguments)
        self.assertIn("failed and changed nothing", message)
        self.assertEqual(self.state()[0], before)
        self.assertEqual(ScheduleSyncLog.objects.filter(status="failed", error_message="boom").count(), 1)
        self.schedule.refresh_from_db()
        self.assertEqual(self.schedule.sync_error, "boom")
        self.assertFalse(McpChange.objects.exists())

    def test_implicit_selection_still_requires_the_active_schedule_and_exact_fields(self):
        arguments = self.preview()["sync_arguments"]
        self.assertIn(
            "Unknown argument 'sheet_id'", self.fails("sync_project_schedule", {**arguments, "sheet_id": "x"})
        )
        self.assertIn("UUID", self.fails("sync_project_schedule", {**arguments, "schedule_id": "nope"}))
        CurrentProjectSchedule.objects.filter(pk=self.schedule.pk).update(is_active=False)
        self.assertIn("not the active schedule", self.fails("sync_project_schedule", arguments))
        self.assertIn("no active schedule", self.fails("preview_schedule_sync"))

    def test_explicit_schedule_sync_keeps_archived_schedule_inactive(self):
        archived = CurrentProjectSchedule.objects.create(
            name="Archived", is_active=False, sheet_id=SHEET_ID, tracks_gid=11, projects_gid=22
        )
        other = self.ok("preview_schedule_sync", {"schedule_id": str(archived.pk)})["sync_arguments"]
        self.assertTrue(other["selected_schedule"])
        self.assertIn(
            "not the active schedule",
            self.fails(
                "sync_project_schedule", {key: value for key, value in other.items() if key != "selected_schedule"}
            ),
        )
        _, result = self.approved("sync_project_schedule", other)
        self.assertEqual(result["schedule_id"], str(archived.pk))
        archived.refresh_from_db()
        self.assertFalse(archived.is_active)
        self.assertEqual(CurrentProjectSchedule.load(), self.schedule)
        self.assertTrue(CurrentProject.objects.filter(schedule=archived, project_title="Solar Kiln v2").exists())
        self.assertTrue(CurrentProject.objects.filter(schedule=self.schedule, project_title="Solar Kiln").exists())

    def test_the_sheet_source_cannot_be_repointed_over_mcp(self):
        values = {"sheet_id": "attacker-sheet"}
        target = {"model": "event.CurrentProjectSchedule", "pk": str(self.schedule.pk), "values": values}
        self.assertIn("cannot be written", self.fails("update_record", target))
        target["values"] = {"tracks_gid": 99}
        self.assertIn("cannot be written", self.fails("update_record", target))
        self.schedule.refresh_from_db()
        self.assertEqual(self.schedule.sheet_id, SHEET_ID)
