from unittest import mock

from django.contrib.admin.models import DELETION, LogEntry
from django.db import IntegrityError

from apps.mcp_server.models import McpApproval, McpCallLog, McpChange
from apps.mcp_server.services.audit.snapshots import SnapshotTooLargeError
from apps.projects.admin.semester import SemesterAdmin
from apps.projects.models import Project, Semester

from ...helpers import decide
from ..support import AdminToolTestCase, make_project, make_semester


class DeleteRecordTests(AdminToolTestCase):
    def setUp(self):
        super().setUp()
        self.semester = make_semester()
        self.project = make_project(self.semester, team_number="3")
        self.arguments = {"model": "projects.Semester", "pk": str(self.semester.pk)}

    def test_preview_then_approved_delete_with_cascade_snapshot(self):
        preview, result = self.approved("delete_record", self.arguments)
        self.assertEqual(preview["pk"], str(self.semester.pk))
        self.assertEqual(preview["would_delete_total"], 2)
        self.assertTrue(any("Team 3" in line for line in preview["would_delete"]))
        self.assertFalse(any("<a" in line for line in preview["would_delete"]))
        self.assertEqual(preview["model_count"], {"semesters": 1, "projects": 1})
        self.assertEqual(result["deleted"], "2025-2 Fall")
        self.assertFalse(Semester.objects.exists() or Project.objects.exists())
        entry = LogEntry.objects.get(action_flag=DELETION)
        self.assertEqual(entry.object_id, str(self.semester.pk))
        change = McpChange.objects.get()
        self.assertEqual(change.operation, "delete")
        self.assertEqual([row["model"] for row in change.before], ["projects.semester", "projects.project"])
        self.assertEqual(change.after, [])

    def test_first_call_changes_nothing(self):
        first = self.ok("delete_record", self.arguments)
        self.assertEqual(first["status"], "approval_required")
        self.assertNotIn("confirmation_code", first)
        self.assertTrue(Semester.objects.exists())
        reason = "Deletes a record and everything I2G Admin deletes with it."
        self.assertEqual(McpApproval.objects.get().reason, reason)

    def test_blocked_deletes_are_refused_in_both_steps(self):
        blocked = ([], {}, {"semester"}, ["Project: <b>x</b>"])
        with mock.patch.object(SemesterAdmin, "get_deleted_objects", return_value=blocked):
            message = self.fails("delete_record", self.arguments)
        self.assertIn("will not delete", message)
        self.assertIn("Project: x", message)
        decide(self.ok("delete_record", self.arguments), self.admin)
        with mock.patch.object(SemesterAdmin, "get_deleted_objects", return_value=blocked):
            self.fails("delete_record", self.arguments)
        self.assertTrue(Semester.objects.exists())
        # The failed call rolled back its claim: the approval is still there for a call that works.
        self.assertEqual(McpApproval.objects.get().status, McpApproval.Status.APPROVED)

    def test_delete_permission_comes_from_the_admin(self):
        with mock.patch.object(SemesterAdmin, "has_delete_permission", return_value=False):
            self.assertIn("does not allow you to delete", self.fails("delete_record", self.arguments))

    def test_too_large_to_snapshot_is_refused(self):
        target = "apps.mcp_server.services.tools.admin.writes.delete.rows_for_delete"
        with mock.patch(target, side_effect=SnapshotTooLargeError("Too many rows.")):
            message = self.approved_fails("delete_record", self.arguments)
        self.assertIn("Delete it in I2G Admin", message)
        self.assertTrue(Semester.objects.exists())

    def test_database_refusal_rolls_back(self):
        with mock.patch.object(SemesterAdmin, "delete_model", side_effect=IntegrityError("protected")):
            self.assertIn("database refused", self.approved_fails("delete_record", self.arguments))
        self.assertTrue(Semester.objects.exists())
        self.assertFalse(LogEntry.objects.filter(action_flag=DELETION).exists())

    def test_write_grant_cannot_delete(self):
        self.connection.access_level = "write"
        self.connection.save(update_fields=["access_level"])
        self.assertIn("does not cover delete_record", self.fails("delete_record", self.arguments))
        self.assertEqual(McpCallLog.objects.get().status, McpCallLog.Status.DENIED)
