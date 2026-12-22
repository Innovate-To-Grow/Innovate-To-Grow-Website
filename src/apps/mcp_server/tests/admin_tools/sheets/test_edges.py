"""Edge paths of the sheet and job tools: failure logs that cannot be written, snapshots too large to finish,
plan warnings, a sync whose sheet turned unsafe after the preview, and a retry that loses a race."""

from types import SimpleNamespace
from unittest.mock import patch

from apps.core.models import BackgroundJob
from apps.event.models import CurrentProjectSchedule, Event, ScheduleSyncLog
from apps.event.services import sync_schedule
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.audit.snapshots import SnapshotTooLargeError
from apps.mcp_server.services.tools.sheets import snapshots
from apps.mcp_server.services.tools.sheets.reports import describe_past_projects_plan, describe_schedule_plan
from apps.mcp_server.tests.admin_tools.jobs.support import JobCase
from apps.mcp_server.tests.helpers import decide

from .support import SHEET_ID, SheetCase

TRACKS = [{"Track": 1, "Room": "Granite", "Class": "CAP"}]
SLOTS = [{"Track": 1, "Order": 1, "Class": "CAP", "Team#": "101", "Project Title": "Kiln"}]
ISSUES = {"unmatched_slots": 0, "slots_without_track": 2}


class ScheduleEdgeTests(SheetCase):
    def setUp(self):
        super().setUp()
        self.schedule = CurrentProjectSchedule.objects.create(
            name="Spring", is_active=True, sheet_id=SHEET_ID, tracks_gid=11, projects_gid=22
        )
        sync_schedule(self.schedule, tracks_records=TRACKS, projects_records=SLOTS)
        self.sheets.tabs = {11: TRACKS, 22: SLOTS}

    def test_a_sheet_that_turned_unsafe_after_the_preview_is_refused(self):
        arguments = self.ok("preview_schedule_sync")["sync_arguments"]
        self.sheets.tabs[22] = [*SLOTS, {**SLOTS[0], "Team#": "102"}]
        self.assertIn("Nothing was changed", self.fails("sync_project_schedule", arguments))

    def test_previews_share_one_recent_sheet_read_but_the_sync_reads_afresh(self):
        with patch("apps.mcp_server.services.tools.sheets.common.PREVIEW_READ_SECONDS", 20):
            arguments = self.ok("preview_schedule_sync")["sync_arguments"]
            self.ok("preview_schedule_sync")
            self.assertEqual(len(self.sheets.opened), 1)
            self.approved("sync_project_schedule", arguments)
        self.assertEqual(len(self.sheets.opened), 3)  # the approval request and the sync each read the sheet

    def test_a_sheet_that_cannot_be_read_at_sync_time_is_a_logged_failure(self):
        arguments = self.ok("preview_schedule_sync")["sync_arguments"]
        decide(self.ok("sync_project_schedule", arguments), self.admin)
        self.sheets.error = RuntimeError("403 PERMISSION_DENIED")
        self.assertIn("Could not read", self.fails("sync_project_schedule", arguments))
        self.assertEqual(ScheduleSyncLog.objects.filter(status="failed").count(), 1)

    def test_a_failure_log_that_cannot_be_written_does_not_hide_the_error(self):
        arguments = self.ok("preview_schedule_sync")["sync_arguments"]
        with (
            patch("apps.event.services.schedule_sync.runner.create_slots", side_effect=RuntimeError("boom")),
            patch("apps.mcp_server.services.tools.sheets.schedule.record_sync_failure", side_effect=OSError),
            self.assertLogs("apps.mcp_server.services.tools.core.context", "ERROR"),
        ):
            self.assertIn("failed and changed nothing", self.approved_fails("sync_project_schedule", arguments))
        self.assertEqual(self.last_call("sync_project_schedule").status, McpCallLog.Status.ERROR)


class ReportAndSnapshotTests(SheetCase):
    def test_schedule_warnings(self):
        deleted = [SimpleNamespace(pk=i, team_number=str(i), project_title="t") for i in range(6)]
        plan = SimpleNamespace(
            projects_created=[], projects_updated=[], projects_unchanged=1, projects_deleted=deleted,
            sections_added=[], sections_removed=[], tracks_added=[], tracks_changed=[], tracks_removed=[],
            slots_before=7, slots_after=1, tracks_rows=1, project_rows=1, grand_winners=0, issues=ISSUES, blocked="",
        )  # fmt: skip
        warnings = describe_schedule_plan(plan)["warnings"]
        self.assertIn("Deletes 6 of 7 current projects.", warnings)
        self.assertTrue(any("slots name a team or track" in warning for warning in warnings))

    def test_past_projects_duplicate_warning(self):
        plan = SimpleNamespace(
            rows_read=1, rows_skipped=0, importable=1, existing=3, to_create=[], to_update=[], to_delete=[],
            duplicate_existing=2, semesters_created=[], semesters_published=[], unchanged=1,
        )  # fmt: skip
        self.assertIn("2 stored projects repeat", " ".join(describe_past_projects_plan(plan)["warnings"]))

    def test_a_snapshot_too_large_to_finish_is_marked(self):
        ctx = SimpleNamespace(side_effects=[], note_side_effect=lambda text: ctx.side_effects.append(text))
        ctx.finish_change = lambda pending, rows: (_ for _ in ()).throw(SnapshotTooLargeError("too many"))
        self.assertFalse(snapshots.finish(ctx, object(), []))
        self.assertFalse(snapshots.finish(ctx, None, []))
        self.assertEqual(ctx.side_effects, [snapshots.TOO_LARGE])


class RetryEdgeTests(JobCase):
    def test_a_retry_that_loses_a_race_changes_nothing(self):
        job = self.job()
        arguments = self.status(job)["retry_arguments"]
        with patch("apps.mcp_server.services.tools.jobs.retry.retry_job", return_value=False):
            self.assertIn("changed state", self.approved_fails("retry_background_job", arguments))
        self.assertEqual(BackgroundJob.objects.get(pk=job.pk).status, BackgroundJob.Status.FAILED)

    def test_a_registration_job_whose_event_lost_its_sheet_is_blocked(self):
        self.connection.allow_delivery = True
        self.connection.save()
        event = self.event()
        Event.objects.filter(pk=event.pk).update(registration_sheet_id="")
        job = self.job(kind="event.registration_sheet_sync", payload={"event_id": str(event.pk)})
        self.assertIn("no longer has a registration sheet", self.status(job)["retry_blocked"])
