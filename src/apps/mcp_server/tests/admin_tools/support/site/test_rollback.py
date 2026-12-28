from urllib.parse import urlsplit

from django.test import override_settings

from apps.cms.models import CMSPage
from apps.mcp_server.models import McpApproval, McpCallLog
from apps.mcp_server.tests.helpers import make_admin, make_connection

from ..workflows import EXECUTE, PREVIEW, WorkflowTests, args


@override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
class RollbackTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        _, created = self.approved(
            "cms_create_page", {"slug": "rollback-test", "route": "/rollback-test", "title": "Original"}
        )
        self.page_id = created["page"]["id"]
        self.approved("cms_update_page", {"page_id": self.page_id, "fields": {"title": "Edited"}})
        self.call = McpCallLog.objects.get(tool="cms_update_page", status=McpCallLog.Status.SUCCESS)
        self.action = args("rollback.apply", call_id=str(self.call.pk))
        self.client.force_login(self.admin)

    def title(self):
        return CMSPage.objects.get(pk=self.page_id).title

    def decision(self, proposal, word):
        url = urlsplit(proposal["approval_url"]).path
        self.assertEqual(self.client.post(url, {"decision": "approve", "confirmation_word": word}).status_code, 302)
        return McpApproval.objects.get(pk=proposal["approval_id"]).status

    def test_uses_admin_visibility_for_foreign_calls(self):
        other = make_admin("other-rollback@example.invalid")
        foreign = McpCallLog.objects.create(
            actor=other,
            connection=make_connection(other),
            tool=self.call.tool,
            status=self.call.status,
            reversibility=self.call.reversibility,
        )
        self.call.changes.update(call=foreign)
        found = self.inspect("rollback.calls")["calls"]
        metadata = next(row for row in found if row["call_id"] == str(foreign.pk))
        self.assertEqual(metadata["actor_id"], str(other.pk))
        self.assertEqual(metadata["connection_id"], str(foreign.connection_id))
        actor_rows = self.inspect("mcp_server.McpCallLog.records", filters={"actor_id": str(other.pk)})["records"]
        self.assertEqual({row["pk"] for row in actor_rows}, {str(foreign.pk)})
        self.assertEqual(actor_rows[0]["actor_id"], str(other.pk))
        detail = self.inspect("rollback.calls", call_id=str(foreign.pk))
        self.assertNotIn("Edited", str(detail))
        self.assertTrue(self.apply("rollback.apply", call_id=str(foreign.pk))["rolled_back"])
        self.assertEqual(self.title(), "Original")

    def test_other_admins_private_workflows_are_not_visible_or_reversible_here(self):
        other = make_admin("other-rollback@example.invalid")
        self.call.actor = other
        self.call.connection = make_connection(other)
        self.call.tool = "execute_admin_operation"
        self.call.save()
        found = self.inspect("rollback.calls")["calls"]
        self.assertNotIn(str(self.call.pk), {row["call_id"] for row in found})
        self.assertIn("No reversible call", self.fails(EXECUTE, self.action))
        self.assertIn("you cannot see it", self.refused("rollback.selected", pks=[str(self.call.pk)]))
        self.assertEqual(self.title(), "Edited")

    def test_bulk_rolls_back_in_order_and_skips_calls_without_effects(self):
        self.approved("cms_update_page", {"page_id": self.page_id, "fields": {"title": "Latest"}})
        later = McpCallLog.objects.filter(tool="cms_update_page", status=McpCallLog.Status.SUCCESS).latest("created_at")
        foreign = make_admin("other-rollback@example.invalid")
        McpCallLog.objects.filter(pk=later.pk).update(actor=foreign, connection=make_connection(foreign))
        no_effect = McpCallLog.objects.create(actor=self.admin, connection=self.connection, tool="whoami")
        self.assertEqual(self.title(), "Latest")
        result = self.apply("rollback.selected", pks=[str(self.call.pk), str(no_effect.pk), str(later.pk)])
        self.assertEqual(result["rolled_back_count"], 2)
        self.assertEqual(len(result["skipped"]), 1)
        self.assertIn("whoami", result["skipped"][0])
        self.assertEqual(self.title(), "Original")

    def test_approved_rollback_restores_original_and_removes_call_from_lookup(self):
        detail = self.inspect("rollback.calls", call_id=str(self.call.pk))
        self.assertEqual(detail["rollback_plan"][0]["undo"], "restore")
        proposal = self.ok(EXECUTE, self.action)
        self.assertEqual(self.title(), "Edited")
        self.assertEqual(self.decision(proposal, "approve"), "approved")
        self.assertTrue(self.ok(EXECUTE, self.action)["rolled_back"])
        self.assertEqual(self.title(), "Original")
        self.assertIn("No reversible call", self.fails(EXECUTE, self.action))

    def test_conflicts_require_exact_overwrite_phrase_and_a_fresh_state(self):
        target = str(self.call.pk)
        CMSPage.objects.filter(pk=self.page_id).update(title="Later")
        self.assertTrue(self.inspect("rollback.calls", call_id=target)["conflicts"])
        self.assertIn("Later changes", self.fails(EXECUTE, self.action))
        force = args("rollback.apply", call_id=target, overwrite_later_changes=True)
        first = self.ok(EXECUTE, force)
        self.assertEqual(self.decision(first, "approve"), "pending")
        self.assertEqual(self.decision(first, "overwrite later changes"), "approved")
        CMSPage.objects.filter(pk=self.page_id).update(title="Changed again")
        self.assertIn("reviewed data changed", self.fails(EXECUTE, force))
        self.assertEqual(self.title(), "Changed again")
        fresh = self.ok(EXECUTE, force)
        self.assertEqual(self.decision(fresh, "overwrite later changes"), "approved")
        self.assertTrue(self.ok(EXECUTE, force)["rolled_back"])
        self.assertEqual(self.title(), "Original")
