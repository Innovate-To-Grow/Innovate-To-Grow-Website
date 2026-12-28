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

    def test_lists_owned_calls_and_denies_foreign_calls(self):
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
        self.assertNotIn(str(foreign.pk), {row["call_id"] for row in found})
        self.assertIn("No reversible call", self.fails(PREVIEW, args("rollback.calls", call_id=str(foreign.pk))))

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
