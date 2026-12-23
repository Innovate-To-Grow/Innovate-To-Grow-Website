from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.admin.models import LogEntry
from django.test import override_settings

from apps.cms.models import CMSAsset
from apps.mail.models import EmailCampaign
from apps.mcp_server.models import McpApproval, McpCallLog, McpChange
from apps.mcp_server.tests.helpers import decide, make_admin
from apps.projects.admin.semester import ProjectInline
from apps.projects.models import Project, Semester

from .. import make_project, make_semester
from . import WorkflowTests, file


class InlineTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.parent = make_semester(is_published=True)
        self.project = make_project(self.parent)
        self.args = {"model": "projects.Semester", "pk": str(self.parent.pk), "values": {}}
        self.add = {"values": {"project_title": "New"}}
        self.update = dict(self.add, pk=str(self.project.pk), values={"team_name": "New team"})
        self.delete = {"delete": True, "pk": str(self.project.pk)}

    def test_inline_paging_reaches_all_rows_when_titles_match(self):
        second = make_project(self.parent)
        query = {"model": "projects.Semester", "pk": str(self.parent.pk), "inline_limit": 1}
        first = self.ok("get_record", query)["inlines"][0]
        self.assertTrue(first["truncated"])
        last = self.ok("get_record", {**query, "inline_offset": first["next_offset"]})["inlines"][0]
        self.assertIsNone(last["next_offset"])
        self.assertEqual({p["pk"] for p in first["rows"] + last["rows"]}, {str(second.pk), str(self.project.pk)})

    @patch("apps.mcp_server.services.tools.admin.bridge.serialize.MAX_M2M_PKS", 1)
    def test_campaign_membership_can_be_read_in_full_without_disclosing_hidden_relations(self):
        other = make_admin("other@example.org")
        campaign = EmailCampaign.objects.create(subject="Test", body="Hello")
        campaign.selected_members.add(self.admin, other)
        query = {"model": "mail.EmailCampaign", "pk": str(campaign.pk)}
        result = self.ok("get_record", query)
        next_page = result["many_to_many_next_offsets"]["selected_members"]
        last = self.ok("get_record", {**query, "m2m_offset": next_page})
        ids = result["many_to_many"]["selected_members"] + last["many_to_many"]["selected_members"]
        self.assertEqual(set(ids), {str(other.pk), str(self.admin.pk)})
        self.assertEqual(last["many_to_many_next_offsets"], {})
        with patch("apps.mcp_server.services.tools.admin.bridge.serialize.visible_names", return_value=set()):
            self.assertFalse(self.ok("get_record", query)["many_to_many"])

    def test_add_and_change_then_delete_through_the_real_inline(self):
        admin = self.ok("describe_model", {"model": self.args["model"], "pk": self.args["pk"]})
        inline = admin["inlines"][0]
        self.assertTrue(inline["permissions"]["add"])
        self.assertIn("project_title", [f["name"] for f in inline["form_fields"]])
        self.approved("update_record", {**self.args, "inlines": {"projects.Project": [self.add, self.update]}})
        self.project.refresh_from_db()
        self.assertEqual(self.project.team_name, "New team")
        self.assertEqual(self.project.project_title, "Smart irrigation")
        self.assertEqual(self.parent.projects.count(), 2)
        self.assertIn("New team", str(McpChange.objects.get().after))
        self.assertIn("added", LogEntry.objects.get(object_id=self.args["pk"]).change_message)
        self.approved("update_record", {**self.args, "inlines": {"projects.Project": [self.delete]}})
        self.assertEqual(self.parent.projects.get().project_title, "New")

    def test_parent_and_child_create_or_neither(self):
        data = {
            "model": self.args["model"],
            "values": {"year": 2029, "season": 1, "is_published": True},
            "inlines": {"projects.Project": [self.add]},
        }
        self.approved("create_record", data)
        self.assertEqual(Semester.objects.get(year=2029).projects.get().project_title, "New")
        data["values"]["year"] = 2030
        data["inlines"] = {"projects.Project": [dict(self.add, values={"project_title": "x" * 1500})]}
        self.assertIn("inline", self.fails("create_record", data))
        self.assertFalse(Semester.objects.filter(year=2030).exists())

    def test_cannot_reparent_forge_management_data_or_edit_unlisted_fields(self):
        other = make_project(make_semester(2028))
        for patch_set in (
            [dict(self.update, pk=str(other.pk))],
            [self.update, self.delete],
            [dict(self.update, values={"semester": str(other.semester_id)})],
            [dict(self.add, model="admin.LogEntry")],
            [dict(self.add, values={"TOTAL_FORMS": 0})],
            [],
            {},
            [{}],
            [dict(self.add, operation="edit")],
            [dict(self.add, values={})],
            [dict(self.add, pk=False)],
            [dict(self.delete, pk="")],
            [dict(self.update, values={"id": "x"})],
        ):
            self.fails("update_record", {**self.args, "inlines": patch_set})
            self.fails("update_record", {**self.args, "inlines": {"projects.Project": patch_set}})
        for changes in (
            {"admin.LogEntry": [self.add]},
            {"projects.Project": [self.update], "projects.project": [self.delete]},
        ):
            self.fails("update_record", {**self.args, "inlines": changes})
        self.assertFalse(McpApproval.objects.exists())
        self.assertEqual(Project.objects.count(), 2)

    def test_permission_and_revision_rechecked_at_execution(self):
        data = {**self.args, "inlines": {"projects.Project": [self.update]}}
        decide(self.ok("update_record", data), self.admin)
        with patch.object(ProjectInline, "has_change_permission", return_value=False):
            self.assertIn("does not allow", self.fails("update_record", data))
        Project.objects.filter(pk=self.project.pk).update(team_name="Concurrent edit")
        self.assertIn("reviewed data changed", self.fails("update_record", data))
        self.assertEqual(Project.objects.get().team_name, "Concurrent edit")


class UploadTests(WorkflowTests):
    def test_upload_goes_to_storage_only_after_real_approval(self):
        value = file("notes.pdf", b"%PDF-1.4\n%%EOF")
        data = {"model": "cms.CMSAsset", "values": {"name": "Brief", "file": value}}
        with TemporaryDirectory() as root, override_settings(MEDIA_ROOT=root):
            review = self.ok("create_record", data)
            self.assertFalse(CMSAsset.objects.exists())
            self.assertNotIn(value["content_base64"], str(McpCallLog.objects.get().arguments))
            self.assertNotIn(value["content_base64"], str(McpApproval.objects.get().arguments))
            decide(review, self.admin)
            self.ok("create_record", data)
            with CMSAsset.objects.get().file.open() as f:
                self.assertEqual(f.read(), b"%PDF-1.4\n%%EOF")

    def test_file_path_invalid_payload_and_oversize_are_rejected_before_review(self):
        for value in (
            "https://example.org",
            "path",
            file("../logo.pdf", b"x"),
            file("file.pdf", b""),
            {"filename": "x", "content_base64": "!"},
            {"filename": "x", "content_base64": 1},
        ):
            self.fails("create_record", {"model": "cms.CMSAsset", "values": {"name": "Logo", "file": value}})
        self.assertFalse(McpApproval.objects.exists())
