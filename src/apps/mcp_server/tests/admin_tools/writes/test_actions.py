from unittest import mock

from django.http import FileResponse, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse

from apps.mail.models import EmailCampaign
from apps.mcp_server.models import McpApproval, McpCallLog, McpChange
from apps.mcp_server.services.audit.snapshots import SnapshotTooLargeError
from apps.projects.admin.semester import SemesterAdmin
from apps.projects.models import Semester

from ..support import AdminToolTestCase, make_project, make_semester


class RunAdminActionTests(AdminToolTestCase):
    def setUp(self):
        super().setUp()
        self.first, self.second = make_semester(2025, 1, is_published=True), make_semester(2025, 2, is_published=True)
        make_project(self.first)
        self.arguments = {
            "model": "projects.Semester",
            "action": "unpublish_selected",
            "pks": [str(self.first.pk), str(self.second.pk)],
        }

    def test_preview_then_run_with_messages_and_snapshots(self):
        preview, result = self.approved("run_admin_action", self.arguments)
        self.assertEqual(preview["description"], "Unpublish selected semesters")
        self.assertEqual({row["repr"] for row in preview["records"]}, {"2025-1 Spring", "2025-2 Fall"})
        self.assertEqual(result["affected"], 2)
        self.assertEqual(result["messages"], [{"level": "success", "message": "2 semester(s) unpublished."}])
        self.assertFalse(Semester.objects.filter(is_published=True).exists())
        change = McpChange.objects.get()
        self.assertEqual(change.operation, "action")
        self.assertEqual(len(change.before), 3)  # both semesters and the first one's project
        self.assertFalse(
            any(row["fields"]["is_published"] for row in change.after if row["model"] == "projects.semester")
        )
        call = McpCallLog.objects.filter(tool="run_admin_action").latest("created_at")
        self.assertEqual(call.reversibility, McpCallLog.Reversibility.PARTIAL)
        self.assertIn("outside the database", call.side_effects)

    def test_delete_selected_requires_approval_and_previews_the_cascade(self):
        args = {**self.arguments, "action": "delete_selected"}
        preview = self.ok("preview_admin_action", args)
        self.assertEqual(sum(preview["model_count"].values()), 3)
        self.assertEqual(Semester.objects.count(), 2)
        self.approved("run_admin_action", args)
        self.assertFalse(Semester.objects.exists())

    def test_refuses_unknown_actions_and_missing_rows(self):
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
            queryset.update(is_published=False)
            return TemplateResponse(request, "admin/base.html", {})

        action = {"unpublish_selected": (renders_page, "unpublish_selected", "Unpub")}
        with mock.patch.object(SemesterAdmin, "get_actions", return_value=action):
            message = self.approved_fails("run_admin_action", self.arguments)
        self.assertIn("run it there", message)
        self.assertEqual(Semester.objects.filter(is_published=True).count(), 2)
        self.assertFalse(McpChange.objects.exists())

    def run_with_response(self, response):
        action = {"unpublish_selected": (lambda modeladmin, request, queryset: response, "unpublish_selected", "U")}
        with mock.patch.object(SemesterAdmin, "get_actions", return_value=action):
            return self.approved("run_admin_action", self.arguments)[1]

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
            self.approved("run_admin_action", self.arguments)
        self.assertFalse(Semester.objects.filter(is_published=True).exists())
        self.assertFalse(McpChange.objects.exists())

    def test_read_only_models_refuse_actions(self):
        message = self.fails("run_admin_action", {**self.arguments, "model": "authn.ContactEmail"})
        self.assertIn("read-only over MCP", message)


class WriteLevelActionTests(AdminToolTestCase):
    """Only campaign draft duplication is immediate. Publishing is externally visible."""

    access_level = "write"

    def setUp(self):
        super().setUp()
        self.semester = make_semester(2025, 1)
        self.publish = {"model": "projects.Semester", "action": "publish_selected", "pks": [str(self.semester.pk)]}

    def test_publishing_semesters_needs_approval_and_can_be_rolled_back(self):
        self.assertIn("Nothing was changed", self.fails("run_admin_action", self.publish))
        self.assertFalse(Semester.objects.get().is_published)
        self.grant("full")
        _, result = self.approved("run_admin_action", self.publish)

        self.assertEqual(result["messages"], [{"level": "success", "message": "1 semester(s) published."}])
        self.assertTrue(Semester.objects.get().is_published)
        call = McpCallLog.objects.get(tool="run_admin_action", status=McpCallLog.Status.SUCCESS)
        self.assertEqual((call.status, call.access), (McpCallLog.Status.SUCCESS, "write"))
        self.assertEqual(McpChange.objects.get(call=call).operation, "action")

    def test_duplicating_a_campaign_creates_a_draft_at_once(self):
        sent = EmailCampaign.objects.create(name="Spring update", subject="Hello", status="sent")

        result = self.ok(
            "run_admin_action",
            {"model": "mail.EmailCampaign", "action": "duplicate_campaigns_action", "pks": [str(sent.pk)]},
        )

        self.assertIn("Created the draft", result["messages"][0]["message"])
        self.assertEqual(EmailCampaign.objects.exclude(pk=sent.pk).get().status, "draft")
        self.assertFalse(McpApproval.objects.exists())

    def test_every_other_action_still_needs_full_access_and_an_approval(self):
        unpublish = {**self.publish, "action": "unpublish_selected"}
        Semester.objects.update(is_published=True)

        message = self.fails("run_admin_action", unpublish)
        self.assertIn("Nothing was changed. This change is destructive (Runs an I2G Admin action", message)
        self.assertIn("This connection has 'Read and edit' access", message)
        self.assertTrue(Semester.objects.get().is_published)
        self.grant("full")
        self.assertEqual(self.ok("run_admin_action", unpublish)["status"], "approval_required")
        self.assertTrue(Semester.objects.get().is_published)

    def test_full_access_prompts_before_publish_and_read_access_cannot_run_actions(self):
        self.grant("full")
        self.assertEqual(self.ok("run_admin_action", self.publish)["status"], "approval_required")
        self.assertFalse(Semester.objects.get().is_published)
        self.grant("read")
        self.assertIn("does not cover run_admin_action", self.fails("run_admin_action", self.publish))
