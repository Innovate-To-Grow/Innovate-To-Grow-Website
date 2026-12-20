"""cms_delete_page: preview + an Admin's approval, the redirect guard, history and a snapshot that restores it all."""

from unittest.mock import patch

from django.contrib.admin.models import DELETION

from apps.cms.admin.cms.cms_page import CMSPageAdmin
from apps.cms.models import CMSPage, RouteRedirect
from apps.mcp_server.models import McpApproval, McpCallLog

from ..helpers import decide
from .base import CmsToolTestCase, make_blocks_widget, make_page


class DeletePageTests(CmsToolTestCase):
    def setUp(self):
        super().setUp()
        self.page = make_page("about")
        make_blocks_widget(self.page)

    def test_first_call_previews_and_changes_nothing(self):
        data = self.call("cms_delete_page", slug="about")

        self.assertEqual(data["status"], "approval_required")
        self.assertEqual((data["preview"]["blocks"], data["preview"]["embed_widgets"]), (3, 1))
        self.assertEqual(McpApproval.objects.get().reason, "Deletes a CMS page with all its blocks.")
        self.assertTrue(CMSPage.objects.filter(pk=self.page.pk).exists())

    def test_approved_call_deletes_logs_and_snapshots_every_row(self):
        data = self.approved("cms_delete_page", slug="about")

        self.assertEqual(data["id"], str(self.page.pk))
        self.assertFalse(CMSPage.objects.filter(pk=self.page.pk).exists())
        self.assertEqual(self.last_log_entry(self.page).action_flag, DELETION)
        change = self.last_change()
        self.assertEqual((change.operation, change.after), ("delete", []))
        models = self.models_in(change.before)
        self.assertEqual(models[0], "cms.cmspage")
        self.assertEqual(models.count("cms.cmsblock"), 3)
        self.assertIn("cms.cmsembedwidget", models)
        self.assertEqual(self.last_call().reversibility, McpCallLog.Reversibility.FULL)

    def test_an_approval_for_other_arguments_does_not_carry_over(self):
        other = make_page("contact")
        decide(self.call("cms_delete_page", slug="about"), self.admin)

        data = self.call("cms_delete_page", slug="contact")

        self.assertEqual(data["status"], "approval_required")
        self.assertTrue(CMSPage.objects.filter(pk=other.pk).exists())
        self.assertEqual(McpApproval.objects.filter(status=McpApproval.Status.PENDING).count(), 1)

    def test_a_page_an_active_redirect_points_to_cannot_be_deleted(self):
        RouteRedirect.objects.create(source_path="/team", destination_path="/about", is_active=True)

        message = self.call_error("cms_delete_page", slug="about")

        self.assertIn("cannot be deleted", message)
        self.assertIn("/team", message)

    def test_refused_without_delete_permission(self):
        with patch.object(CMSPageAdmin, "has_delete_permission", return_value=False):
            message = self.call_error("cms_delete_page", slug="about")

        self.assertIn("does not allow you to delete", message)
