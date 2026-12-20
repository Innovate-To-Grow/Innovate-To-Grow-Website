"""preview_past_projects_sync and sync_past_projects: a dry run that creates no semester, a sync bound to it, and a
rollback that restores the projects and semesters."""

from unittest.mock import patch

from apps.mcp_server.models import McpCallLog, McpChange
from apps.mcp_server.services.audit.rollback import rollback_call
from apps.mcp_server.tests.helpers import decide
from apps.projects.models import PastProjectsSheetConfig, PastProjectSyncLog, Project, Semester

from .support import SHEET_ID, SheetCase

TAB = "Past-Projects-WEB-LIVE"


def row(team, title, term="2024-2 Fall", cls="CSE"):
    return {"Year-Semester": term, "Class": cls, "Team#": team, "Project Title": title, "Team Name": "T"}


class PastProjectsSyncTests(SheetCase):
    def setUp(self):
        super().setUp()
        self.config = PastProjectsSheetConfig.objects.create(
            name="Prod", is_active=True, sheet_id=SHEET_ID, worksheet_name=TAB
        )
        self.fall = Semester.objects.create(year=2024, season=2, is_published=True)
        self.hidden = Semester.objects.create(year=2023, season=1, is_published=False)
        sheet = {"semester": self.fall, "source": Project.Source.SHEET, "class_code": "CSE", "team_name": "T"}
        self.kept = Project.objects.create(team_number="101", project_title="Kept", **sheet)
        self.renamed = Project.objects.create(team_number="102", project_title="Old title", **sheet)
        self.stale = Project.objects.create(team_number="103", project_title="Gone from sheet", **sheet)
        self.manual = Project.objects.create(semester=self.fall, team_number="103", project_title="Manual")
        self.sheets.tabs = {
            TAB: [
                row("101", "Kept"),
                row("102", "New title"),
                row("201", "Brand new", term="2027-1 Spring"),
                row("202", "Republished", term="2023-1 Spring"),
                row("202", "Repeated", term="2023-1 Spring"),
                row("", "", term="bad"),
            ]
        }

    def preview(self):
        return self.ok("preview_past_projects_sync")

    def test_preview_counts_changes_and_creates_nothing(self):
        semesters = Semester.objects.count()
        preview = self.preview()
        self.assertEqual(Semester.objects.count(), semesters)
        self.hidden.refresh_from_db()
        self.assertFalse(self.hidden.is_published)
        self.assertEqual(preview["changes"]["projects"], {"created": 2, "updated": 1, "deleted": 1, "unchanged": 1})
        self.assertEqual(preview["changes"]["semesters_created"], ["2027-1 Spring"])
        self.assertEqual(preview["changes"]["semesters_published"], ["2023-1 Spring"])
        self.assertEqual(preview["issues"]["skipped_rows"], 2)
        self.assertEqual(preview["affected"]["projects_deleted"]["listed"][0]["id"], str(self.stale.pk))
        self.assertFalse(PastProjectSyncLog.objects.exists())
        self.assert_no_secret(preview)

    def test_sync_applies_the_preview_and_rolls_back(self):
        preview, result = self.approved("sync_past_projects", self.preview()["sync_arguments"])
        self.assertEqual(preview["changes"]["projects"]["deleted"], 1)
        self.assertIn("2 created, 1 updated, 1 deleted", result["summary"])
        self.assertIn("roll the call back", result["rollback"])
        self.assertFalse(Project.objects.filter(pk=self.stale.pk).exists())
        self.assertTrue(Project.objects.filter(pk=self.manual.pk).exists())
        self.assertTrue(Semester.objects.filter(year=2027, season=1).exists())
        call = self.last_call("sync_past_projects")
        self.assertEqual(call.reversibility, McpCallLog.Reversibility.PARTIAL)  # the sync log stays
        self.assertTrue(PastProjectSyncLog.objects.filter(status="success").exists())

        outcome = rollback_call(call, actor=self.admin)
        self.assertTrue(outcome["rolled_back"], outcome)
        self.renamed.refresh_from_db()
        self.assertEqual(self.renamed.project_title, "Old title")
        self.assertTrue(Project.objects.filter(pk=self.stale.pk).exists())
        self.assertFalse(Project.objects.filter(project_title="Brand new").exists())
        self.assertFalse(Semester.objects.filter(year=2027).exists())
        self.hidden.refresh_from_db()
        self.assertFalse(self.hidden.is_published)

    def test_stale_and_replayed_revisions_are_refused(self):
        arguments = self.preview()["sync_arguments"]
        self.sheets.tabs[TAB].append(row("301", "Late"))
        self.assertIn("changed since", self.fails("sync_past_projects", arguments))
        arguments = self.preview()["sync_arguments"]
        Project.objects.filter(pk=self.kept.pk).update(abstract="edited")
        self.assertIn("changed since", self.fails("sync_past_projects", arguments))
        arguments = self.preview()["sync_arguments"]
        self.approved("sync_past_projects", arguments)
        self.assertIn("changed since", self.fails("sync_past_projects", arguments))
        self.assertEqual(PastProjectSyncLog.objects.count(), 1)

    def test_a_sheet_with_nothing_importable_is_blocked(self):
        self.sheets.tabs[TAB] = [row("", "", term="bad")]
        preview = self.preview()
        self.assertIn("no importable", preview["blocked"])
        self.assertNotIn("sync_arguments", preview)
        arguments = {"config_id": str(self.config.pk), "revision": "x"}
        self.assertIn("no importable", self.fails("sync_past_projects", arguments))

    def test_large_deletions_are_flagged(self):
        sheet = {"semester": self.fall, "source": Project.Source.SHEET, "class_code": "ME"}
        for number in range(10):
            Project.objects.create(team_number=f"9{number}", project_title=f"Old {number}", **sheet)
        self.assertIn("Deletes 11 of 13", self.preview()["warnings"][0])

    def test_failures_roll_back_and_keep_the_failure_log(self):
        arguments = self.preview()["sync_arguments"]
        with patch("django.db.models.query.QuerySet.bulk_update", side_effect=RuntimeError("db down")):
            self.assertIn("failed and changed nothing", self.approved_fails("sync_past_projects", arguments))
        self.assertTrue(Project.objects.filter(pk=self.stale.pk).exists())
        self.assertFalse(Semester.objects.filter(year=2027).exists())
        self.assertEqual(PastProjectSyncLog.objects.filter(status="failed", error_message="db down").count(), 1)
        self.assertFalse(McpChange.objects.exists())

    def test_a_sheet_that_cannot_be_read_at_sync_time_is_a_logged_failure(self):
        arguments = self.preview()["sync_arguments"]
        decide(self.ok("sync_past_projects", arguments), self.admin)
        self.sheets.error = RuntimeError(f"403 for {SHEET_ID}")
        self.assertIn("Could not read", self.fails("sync_past_projects", arguments))
        log = PastProjectSyncLog.objects.get(status="failed")
        self.assertTrue(Project.objects.filter(pk=self.stale.pk).exists())
        self.config.refresh_from_db()
        self.assertTrue(log.error_message and self.config.sync_error)

    def test_configuration_and_argument_errors(self):
        arguments = self.preview()["sync_arguments"]
        self.assertIn("exactly", self.fails("sync_past_projects", {"revision": arguments["revision"]}))
        self.sheets.error = RuntimeError("PERMISSION_DENIED")
        self.assertIn("Could not read", self.fails("preview_past_projects_sync"))
        PastProjectsSheetConfig.objects.filter(pk=self.config.pk).update(is_active=False)
        self.assertIn("not the active", self.fails("sync_past_projects", arguments))
        self.assertIn("No Project Resources", self.fails("preview_past_projects_sync"))

    def test_too_many_rows_to_snapshot_still_syncs_but_is_marked(self):
        arguments = self.preview()["sync_arguments"]
        with patch("apps.mcp_server.services.audit.snapshots.MAX_SNAPSHOT_ROWS", 2):  # 3 rows before
            result = self.approved("sync_past_projects", arguments)[1]
        self.assertIn("cannot be rolled back", result["rollback"])
        call = self.last_call("sync_past_projects")
        self.assertEqual(call.reversibility, McpCallLog.Reversibility.IRREVERSIBLE)
        self.assertIn("rollback snapshot", call.side_effects)

    def test_a_sync_whose_result_is_too_large_to_snapshot_says_so(self):
        arguments = self.preview()["sync_arguments"]
        with patch("apps.mcp_server.services.audit.snapshots.MAX_SNAPSHOT_ROWS", 4):  # 3 rows before, 5 after
            result = self.approved("sync_past_projects", arguments)[1]
        self.assertIn("cannot be rolled back", result["rollback"])
        self.assertEqual(self.last_call("sync_past_projects").reversibility, McpCallLog.Reversibility.IRREVERSIBLE)
