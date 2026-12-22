from unittest import mock

from django.contrib.admin.models import ADDITION, LogEntry
from django.db import IntegrityError

from apps.cms.models import Menu
from apps.mcp_server.models import McpCallLog, McpChange
from apps.projects.admin.semester import SemesterAdmin
from apps.projects.models import Project, Semester

from ..support import AdminToolTestCase, make_semester


class CreateRecordTests(AdminToolTestCase):
    access_level = "write"

    def create(self, model, values):
        return self.ok("create_record", {"model": model, "values": values})

    def test_creates_through_the_admin_form_with_history_and_snapshot(self):
        self.grant("full")
        _, data = self.approved(
            "create_record", {"model": "projects.Semester", "values": {"year": 2026, "season": 1, "is_published": True}}
        )
        semester = Semester.objects.get(pk=data["pk"])
        self.assertEqual((semester.label, semester.is_published), ("2026-1 Spring", True))
        self.assertEqual(data["repr"], "2026-1 Spring")
        self.assertEqual(data["record"]["label"], "2026-1 Spring")
        self.assertIn(f"/admin/projects/semester/{semester.pk}/change/", data["admin_url"])
        self.assertEqual(data["messages"], [])
        entry = LogEntry.objects.get(object_id=str(semester.pk))
        self.assertEqual((entry.action_flag, entry.user_id), (ADDITION, self.admin.pk))
        change = McpChange.objects.get()
        self.assertEqual(
            (change.operation, change.model_label, change.object_pk), ("create", "projects.Semester", str(semester.pk))
        )
        self.assertEqual(change.before, [])
        self.assertEqual(change.after[0]["fields"]["year"], 2026)
        self.assertEqual(change.call.reversibility, McpCallLog.Reversibility.FULL)

    def test_foreign_key_by_attname_and_json_and_save_model_hook(self):
        semester = make_semester()
        data = self.create("projects.Project", {"semester_id": str(semester.pk), "project_title": "Drones"})
        self.assertEqual(Project.objects.get(pk=data["pk"]).semester, semester)
        data = {"model": "cms.Menu", "values": {"name": "side_nav", "items": [{"title": "Home", "url": "/"}]}}
        self.assertIn("public site", self.fails("create_record", data))
        self.grant("full")
        _, menu = self.approved("create_record", data)
        saved = Menu.objects.get(pk=menu["pk"])
        self.assertEqual(saved.display_name, "Side Nav")  # MenuAdmin.save_model ran
        self.assertEqual(saved.items, [{"title": "Home", "url": "/"}])

    def test_form_validation_errors_are_returned_per_field(self):
        message = self.fails("create_record", {"model": "projects.Semester", "values": {"year": "soon", "season": 9}})
        self.assertIn('"year"', message)
        self.assertIn('"season"', message)
        make_semester(2026, 1)
        message = self.fails("create_record", {"model": "projects.Semester", "values": {"year": 2026, "season": 1}})
        self.assertIn("non_field_errors", message)
        message = self.fails("create_record", {"model": "cms.Menu", "values": {"name": "x", "items": {"bad": 1}}})
        self.assertIn("items", message)
        self.assertFalse(McpChange.objects.exists())

    def test_refuses_denied_readonly_unknown_and_missing_fields(self):
        cases = {
            "readonly": ({"label": "x", "year": 2026, "season": 1}, "read-only in I2G Admin"),
            "unknown": ({"nope": 1}, "Fields you can set: year, season, is_published"),
            "missing": ({"year": 2026}, "Missing required fields: season"),
            "empty": ({}, "'values' is empty"),
        }
        for name, (values, expected) in cases.items():
            with self.subTest(name):
                self.assertIn(expected, self.fails("create_record", {"model": "projects.Semester", "values": values}))
        self.assertIn("'values' is required", self.fails("create_record", {"model": "projects.Semester"}))
        message = self.fails("create_record", {"model": "authn.Member", "values": {"is_staff": True}})
        self.assertIn("cannot be written over MCP", message)

    def test_read_only_models_and_admin_permission(self):
        self.assertIn(
            "read-only over MCP", self.fails("create_record", {"model": "authn.ContactEmail", "values": {"a": 1}})
        )
        with mock.patch.object(SemesterAdmin, "has_add_permission", return_value=False):
            message = self.fails("create_record", {"model": "projects.Semester", "values": {"year": 1, "season": 1}})
        self.assertIn("does not allow you to add", message)
        self.assertEqual(McpCallLog.objects.filter(status=McpCallLog.Status.DENIED).count(), 1)

    def test_integrity_errors_become_tool_errors(self):
        with mock.patch.object(SemesterAdmin, "save_model", side_effect=IntegrityError("dup")):
            message = self.fails("create_record", {"model": "projects.Semester", "values": {"year": 2030, "season": 1}})
        self.assertIn("database refused", message)
        self.assertFalse(Semester.objects.filter(year=2030).exists())

    def test_read_grant_cannot_call_write_tools(self):
        self.connection.access_level = "read"
        self.connection.save(update_fields=["access_level"])
        message = self.fails("create_record", {"model": "projects.Semester", "values": {"year": 2026, "season": 1}})
        self.assertIn("does not cover create_record", message)
