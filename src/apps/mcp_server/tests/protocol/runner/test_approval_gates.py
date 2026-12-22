"""A write that is destructive only for some calls asks for the approval itself (``ctx.require_approval``): that call
is rolled back and answered with a request on a full-access connection, refused on a narrower one, and runs once an
Admin approved it. Every other call of the same tool runs at once."""

from apps.mcp_server.models import McpApproval, McpCallLog, McpChange, McpConnection

from ...helpers import decide
from .base import RunnerTestCase

Status = McpCallLog.Status


class DynamicGateTests(RunnerTestCase):
    def test_a_harmless_call_runs_at_once(self):
        result = self.mcp.call("guarded_rename", {"name": "Bob"})

        self.assertEqual(result["structuredContent"], {"renamed": "Bob"})
        self.assertFalse(McpApproval.objects.exists())

    def test_a_destructive_call_is_rolled_back_into_a_request(self):
        data = self.mcp.call("guarded_rename", {"name": "Eve"})["structuredContent"]

        self.assertEqual(data["status"], "approval_required")
        self.assertEqual((data["reason"], data["preview"]), ("Renames the owner to Eve.", {"would_rename": "Eve"}))
        self.assertEqual(self.first_name(), "Ada")
        self.assertFalse(McpChange.objects.exists())
        self.assertEqual(self.last_call().status, Status.APPROVAL_REQUIRED)

    def test_it_runs_once_an_admin_approved_it(self):
        decide(self.mcp.call("guarded_rename", {"name": "Eve"})["structuredContent"], self.owner)

        result = self.mcp.call("guarded_rename", {"name": "Eve"})

        self.assertEqual(result["structuredContent"], {"renamed": "Eve"})
        self.assertEqual(self.first_name(), "Eve")
        self.assertEqual(McpApproval.objects.get().status, McpApproval.Status.USED)
        self.assertEqual(McpChange.objects.get().call, self.last_call())


class NarrowerConnectionTests(RunnerTestCase):
    access_level = McpConnection.AccessLevel.WRITE

    def test_a_destructive_call_is_refused_with_how_to_get_it_done(self):
        result = self.mcp.call("guarded_rename", {"name": "Eve"})

        self.assertTrue(result["isError"])
        text = result["content"][0]["text"]
        self.assertIn("Nothing was changed. This change is destructive (Renames the owner to Eve.)", text)
        self.assertIn("'Read and edit' access: ask the user to make the change in I2G Admin, or to reconnect", text)
        self.assertEqual((self.first_name(), self.last_call().status), ("Ada", Status.DENIED))
        self.assertFalse(McpApproval.objects.exists())

    def test_the_tools_guidance_comes_before_the_advice_to_reconnect(self):
        text = self.mcp.call("guarded_rename", {"name": "Mallory"})["content"][0]["text"]

        self.assertIn(
            "'Read and edit' access. Rename the owner to someone else instead. To make the destructive change itself, "
            "ask the user to make it in I2G Admin, or to reconnect with the wider level.",
            text,
        )
        self.assertEqual((self.first_name(), self.last_call().status), ("Ada", Status.DENIED))

    def test_harmless_calls_and_plain_writes_still_run(self):
        self.assertFalse(self.mcp.call("guarded_rename", {"name": "Bob"})["isError"])
        self.assertFalse(self.mcp.call("rename_me", {"name": "Carl"})["isError"])

        self.assertEqual(self.first_name(), "Carl")

    def test_a_full_access_tool_is_not_offered(self):
        result = self.mcp.call("destroy", {"name": "Eve"})

        self.assertTrue(result["isError"])
        self.assertIn("does not cover destroy", result["content"][0]["text"])
        self.assertFalse(McpApproval.objects.exists())
