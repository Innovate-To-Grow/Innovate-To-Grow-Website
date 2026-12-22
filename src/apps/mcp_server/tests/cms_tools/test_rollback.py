"""Rolling back CMS tool calls: a route change's redirect is switched off (redirects cannot be deleted), and the
redirect edge sync's later bookkeeping is no conflict. A block write snapshots the whole page but changes one block:
its rollback writes back only that block, and moves the page's updated_at (R2-F-04)."""

from django.utils import timezone

from apps.cms.models import CMSBlock, CMSPage, RouteRedirect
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


class BlockEditRollbackTests(CmsToolTestCase):
    def setUp(self):
        super().setUp()
        self.page = make_page("about", status="draft")
        self.ids = self.block_ids(self.page)
        self.call("cms_update_block", slug="about", block_id=self.ids[1], data={"body_html": "<p>B2</p>"})
        self.mcp_call = self.last_call()

    def test_a_later_edit_to_another_block_is_no_conflict_and_stays(self):
        CMSBlock.objects.filter(pk=self.ids[2]).update(data={"body_html": "<p>C by hand</p>"})
        read = CMSPage.objects.get(pk=self.page.pk).updated_at
        plan = rollback_plan(open_changes(self.mcp_call))

        result = rollback_call(self.mcp_call, actor=self.admin)

        self.assertTrue(result["rolled_back"], result)
        self.assertEqual(self.bodies(self.page), ["<p>A</p>", "<p>B</p>", "<p>C by hand</p>"])
        only_the_edited_block = [("cms.cmsblock", self.ids[1])]
        self.assertEqual([(step["model"], step["pk"]) for step in plan], only_the_edited_block)
        self.assertEqual([(step["model"], step["pk"]) for step in result["restored"]], only_the_edited_block)
        self.assertGreater(CMSPage.objects.get(pk=self.page.pk).updated_at, read)  # a read from before is stale
        history = self.last_log_entry(self.page).change_message
        self.assertEqual(history, f"Rolled back MCP call {self.mcp_call.pk} (cms_update_block)")
        stale = self.call_error("cms_move_blocks", slug="about", order=self.ids, expected_updated_at=read.isoformat())
        self.assertIn("changed since you read it", stale)

    def test_a_later_edit_to_the_block_it_changed_is_still_a_conflict(self):
        CMSBlock.objects.filter(pk=self.ids[1]).update(data={"body_html": "<p>B3</p>"})

        result = rollback_call(self.mcp_call, actor=self.admin)

        self.assertFalse(result["rolled_back"])
        conflicts = [(conflict["model"], conflict["pk"], conflict["fields"]) for conflict in result["conflicts"]]
        self.assertEqual(conflicts, [("cms.cmsblock", self.ids[1], ["data"])])
        self.assertEqual(self.bodies(self.page), ["<p>A</p>", "<p>B3</p>", "<p>C</p>"])
