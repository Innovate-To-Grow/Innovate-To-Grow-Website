"""Out-of-band approval of a full-access tool: the first call stores a request and changes nothing, an Admin decides
in I2G Admin, and only then does the same call (same connection, tool and arguments) run, once."""

from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from apps.mcp_server.models import McpApproval, McpCallLog
from apps.mcp_server.services.tools.core import ToolError, approvals
from apps.mcp_server.tests.helpers import McpTestClient, decide, make_connection, make_token

from .base import RunnerTestCase
from .tools import DESTROY, registered

Status = McpCallLog.Status


class ApprovalFlowTests(RunnerTestCase):
    def request(self, arguments=None, client=None, tool="destroy") -> dict:
        result = (client or self.mcp).call(tool, arguments or {"name": "Eve"})
        self.assertFalse(result["isError"], result)
        data = result["structuredContent"]
        self.assertEqual(data["status"], "approval_required", data)
        return data

    def run_ok(self, arguments=None) -> dict:
        result = self.mcp.call("destroy", arguments or {"name": "Eve"})
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]

    def test_the_first_call_changes_nothing_and_cannot_approve_itself(self):
        data = self.request()

        approval = McpApproval.objects.get()
        self.assertEqual(data["approval_id"], str(approval.pk))
        self.assertEqual(data["preview"], {"would_rename": "Eve"})
        self.assertEqual(data["reason"], "Destroy: a destructive tool.")
        self.assertTrue(data["approval_url"].endswith(reverse(approvals.DECISION_URL, args=[approval.pk])))
        self.assertIn(data["expires_in_seconds"], (599, 600))
        self.assertIn("only a signed-in Admin can approve it", data["next_step"])
        self.assertFalse([key for key in data if "code" in key or "token" in key])
        self.assertEqual(self.first_name(), "Ada")
        call = self.last_call()
        self.assertEqual(call.status, Status.APPROVAL_REQUIRED)
        self.assertIn(str(approval.pk), call.result_summary)
        self.assertEqual((approval.status, approval.request_call), (McpApproval.Status.PENDING, call))
        self.assertEqual(approval.arguments, {"name": "Eve"})
        self.assertEqual(approval.arguments_hash, approvals.arguments_hash({"name": "Eve"}))
        self.assertEqual(approval.state_label(), "Waiting for an Admin")

    def test_asking_again_before_a_decision_reuses_the_request(self):
        first, second = self.request(), self.request()

        self.assertEqual(first["approval_id"], second["approval_id"])
        self.assertEqual(McpApproval.objects.count(), 1)

    def test_an_approved_call_runs_once(self):
        decide(self.request(), self.owner)

        self.assertEqual(self.run_ok(), {"renamed": "Eve"})

        self.assertEqual(self.first_name(), "Eve")
        approval = McpApproval.objects.get()
        call = self.last_call()
        self.assertEqual((approval.status, approval.execution_call), (McpApproval.Status.USED, call))
        self.assertEqual(approval.decided_by, self.owner)
        self.assertIsNotNone(approval.used_at)
        self.assertEqual(call.status, Status.SUCCESS)
        again = self.request()
        self.assertNotEqual(again["approval_id"], str(approval.pk))

    def test_argument_order_does_not_matter(self):
        decide(self.request({"name": "Eve", "side_effect": False}), self.owner)

        self.assertEqual(self.run_ok({"side_effect": False, "name": "Eve"}), {"renamed": "Eve"})

    def test_a_denied_call_is_refused_until_the_denial_lapses(self):
        decide(self.request(), self.owner, approve=False)

        result = self.mcp.call("destroy", {"name": "Eve"})

        self.assertTrue(result["isError"])
        self.assertIn(approvals.DENIED, result["content"][0]["text"])
        self.assertEqual((self.first_name(), self.last_call().status), ("Ada", Status.DENIED))
        McpApproval.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.request()["status"], "approval_required")
        self.assertEqual(McpApproval.objects.count(), 2)

    def test_a_request_nobody_decides_lapses(self):
        self.request()
        McpApproval.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        approval = McpApproval.objects.get()

        self.assertFalse(approvals.decide(approval, by=self.owner, approve=True))
        self.assertTrue(approval.is_lapsed)
        self.assertFalse(approval.is_open)
        self.assertEqual(approval.state_label(), "Lapsed")
        self.request()
        self.assertEqual((McpApproval.objects.count(), self.first_name()), (2, "Ada"))

    def test_an_approval_nobody_uses_lapses(self):
        decide(self.request(), self.owner)
        McpApproval.objects.update(expires_at=timezone.now() - timedelta(seconds=1))

        self.request()

        self.assertEqual(self.first_name(), "Ada")
        self.assertTrue(McpApproval.objects.get(status=McpApproval.Status.APPROVED).is_lapsed)

    def test_an_approval_covers_only_its_exact_call(self):
        decide(self.request(), self.owner)
        other_tool = DESTROY.__class__(**{**DESTROY.__dict__, "name": "destroy_too"})
        other_connection = McpTestClient(make_token(make_connection(self.owner)))

        self.request({"name": "Mallory"})
        self.request(client=other_connection)
        with registered(DESTROY, other_tool):
            self.request(tool="destroy_too")
            self.assertEqual(self.first_name(), "Ada")
            self.assertEqual(self.run_ok(), {"renamed": "Eve"})
        self.assertEqual(McpApproval.objects.filter(status=McpApproval.Status.PENDING).count(), 3)

    def test_a_failed_call_leaves_the_approval_unused(self):
        arguments = {"name": "Eve", "fail": "tool"}
        decide(self.request(arguments), self.owner)

        result = self.mcp.call("destroy", arguments)

        self.assertTrue(result["isError"])
        self.assertEqual(self.first_name(), "Ada")
        approval = McpApproval.objects.get()
        self.assertEqual((approval.status, approval.used_at), (McpApproval.Status.APPROVED, None))

    def test_no_decision_once_the_connection_is_revoked_or_expired(self):
        self.request()
        approval = McpApproval.objects.get()

        self.connection.revoked_at = timezone.now()
        self.connection.save(update_fields=["revoked_at"])
        self.assertFalse(approvals.decide(approval, by=self.owner, approve=True))
        self.connection.revoked_at = None
        self.connection.expires_at = timezone.now() - timedelta(seconds=1)
        self.connection.save(update_fields=["revoked_at", "expires_at"])
        self.assertFalse(approvals.decide(approval, by=self.owner, approve=True))
        self.assertEqual(McpApproval.objects.get().status, McpApproval.Status.PENDING)

    def test_an_approval_cannot_be_claimed_twice(self):
        decide(self.request(), self.owner)
        approval = McpApproval.objects.get()

        approvals.claim(approval, self.last_call())

        with self.assertRaisesMessage(ToolError, approvals.USED_UP):
            approvals.claim(approval, self.last_call())
