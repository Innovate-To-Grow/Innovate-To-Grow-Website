"""Rolling back CMS tool calls: a route change's redirect is switched off (redirects cannot be deleted), and the
redirect edge sync's later bookkeeping is no conflict."""

from django.utils import timezone

from apps.cms.models import CMSPage, RouteRedirect
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.audit.display import rollback_plan
from apps.mcp_server.services.audit.rollback import open_changes, rollback_call

from .base import CmsToolTestCase, make_page


class RouteChangeRollbackTests(CmsToolTestCase):
    def setUp(self):
        super().setUp()
        self.page = make_page("about")
        self.approved("cms_update_page", slug="about", fields={"route": "/about-us"})  # a published page moves
        self.mcp_call = self.last_call()
        self.redirect = RouteRedirect.objects.get(source_path="/about")

    def test_the_redirect_the_call_created_is_deactivated_not_deleted(self):
        self.assertEqual(self.mcp_call.reversibility, McpCallLog.Reversibility.FULL)
        plan = rollback_plan(open_changes(self.mcp_call))
        self.assertIn("deactivate", [step["undo"] for step in plan])
        RouteRedirect.objects.filter(pk=self.redirect.pk).update(
            edge_sync_status="synced", edge_synced_at=timezone.now(), edge_sync_attempted_at=timezone.now()
        )

        result = rollback_call(self.mcp_call, actor=self.admin)

        self.assertTrue(result["rolled_back"], result)
        self.assertEqual(result["conflicts"], [])
        self.assertIn("deactivated", [step["action"] for step in result["restored"]])
        self.assertEqual(CMSPage.objects.get(pk=self.page.pk).route, "/about")
        self.redirect.refresh_from_db()
        self.assertFalse(self.redirect.is_active)

    def test_a_later_edit_of_the_redirect_is_still_a_conflict(self):
        RouteRedirect.objects.filter(pk=self.redirect.pk).update(notes="Edited later")

        result = rollback_call(self.mcp_call, actor=self.admin)

        self.assertFalse(result["rolled_back"])
        self.assertEqual([c["fields"] for c in result["conflicts"]], [["notes"]])
