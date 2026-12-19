from unittest import mock

from django.http import FileResponse, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse

from apps.mcp_server.models import McpCallLog, McpChange
from apps.mcp_server.services.audit.snapshots import SnapshotTooLargeError
from apps.projects.admin.semester import SemesterAdmin
from apps.projects.models import Semester

from ..support import AdminToolTestCase, make_project, make_semester


class RunAdminActionTests(AdminToolTestCase):
    def setUp(self):
        super().setUp()
        self.first, self.second = make_semester(2025, 1), make_semester(2025, 2)
        make_project(self.first)
        self.arguments = {
            "model": "projects.Semester",
            "action": "publish_selected",
            "pks": [str(self.first.pk), str(self.second.pk)],
        }

    def test_preview_then_run_with_messages_and_snapshots(self):
        preview, result = self.confirmed("run_admin_action", self.arguments)
        self.assertEqual(preview["description"], "Publish selected semesters")
        self.assertEqual({row["repr"] for row in preview["records"]}, {"2025-1 Spring", "2025-2 Fall"})
        self.assertEqual(result["affected"], 2)
        self.assertEqual(result["messages"], [{"level": "success", "message": "2 semester(s) published."}])
        self.assertEqual(Semester.objects.filter(is_published=True).count(), 2)
        change = McpChange.objects.get()
        self.assertEqual(change.operation, "action")
        self.assertEqual(len(change.before), 3)  # both semesters and the first one's project
        self.assertTrue(
            all(row["fields"]["is_published"] for row in change.after if row["model"] == "projects.semester")
        )
        call = McpCallLog.objects.filter(tool="run_admin_action").latest("created_at")
        self.assertEqual(call.reversibility, McpCallLog.Reversibility.PARTIAL)
        self.assertIn("outside the database", call.side_effects)

    def test_refuses_delete_selected_unknown_actions_and_missing_rows(self):
        message = self.fails("run_admin_action", {**self.arguments, "action": "delete_selected"})
        self.assertIn("Use delete_record", message)
        message = self.fails("run_admin_action", {**self.arguments, "action": "nope"})
        self.assertIn("Available: ", message)
        self.assertIn("publish_selected", message)
        missing = {**self.arguments, "pks": ["00000000-0000-0000-0000-000000000000"]}
        self.assertIn("No semester with pk", self.fails("run_admin_action", missing))
        self.assertIn("Invalid input", self.fails("run_admin_action", {**self.arguments, "pks": ["nope"]}))
        for pks in ([], [{"a": 1}], ["x"] * 101, None):
            self.assertIn("1 to 100", self.fails("run_admin_action", {**self.arguments, "pks": pks}))

    def test_intermediate_page_rolls_back(self):
        def renders_page(modeladmin, request, queryset):
            queryset.update(is_published=True)
            return TemplateResponse(request, "admin/base.html", {})

        action = {"publish_selected": (renders_page, "publish_selected", "Pub")}
        with mock.patch.object(SemesterAdmin, "get_actions", return_value=action):
            message = self.confirm_fails("run_admin_action", self.arguments)
        self.assertIn("run it there", message)
        self.assertFalse(Semester.objects.filter(is_published=True).exists())
        self.assertFalse(McpChange.objects.exists())

    def run_with_response(self, response):
        action = {"publish_selected": (lambda modeladmin, request, queryset: response, "publish_selected", "Pub")}
        with mock.patch.object(SemesterAdmin, "get_actions", return_value=action):
            return self.confirmed("run_admin_action", self.arguments)[1]

    def test_redirects_and_files_finish(self):
        self.assertNotIn("note", self.run_with_response(HttpResponseRedirect("/admin/")))
        self.assertNotIn("note", self.run_with_response(HttpResponse("ignored", status=302)))
        self.assertIn("not delivered", self.run_with_response(FileResponse(iter([b"x"]), filename="a.csv"))["note"])
        attachment = HttpResponse("a,b")
        attachment["Content-Disposition"] = 'attachment; filename="a.csv"'
        self.assertIn("not delivered", self.run_with_response(attachment)["note"])

    def test_too_large_snapshot_still_runs(self):
        with mock.patch(
            "apps.mcp_server.services.tools.core.context.ToolContext.begin_change",
            side_effect=SnapshotTooLargeError("big"),
        ):
            self.confirmed("run_admin_action", self.arguments)
        self.assertEqual(Semester.objects.filter(is_published=True).count(), 2)
        self.assertFalse(McpChange.objects.exists())

    def test_read_only_models_refuse_actions(self):
        message = self.fails("run_admin_action", {**self.arguments, "model": "authn.ContactEmail"})
        self.assertIn("read-only over MCP", message)
