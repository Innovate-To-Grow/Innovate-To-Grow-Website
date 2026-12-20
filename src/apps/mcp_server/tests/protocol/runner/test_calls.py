"""``tools/call`` outcomes: each ends as a tool result (never a protocol error) and one ``McpCallLog`` row."""

from unittest.mock import patch

from apps.mcp_server.models import McpCallLog, McpChange, McpConnection
from apps.mcp_server.services.protocol import jsonrpc

from .base import RunnerTestCase

Status = McpCallLog.Status
RUNNER = "apps.mcp_server.services.tools.core.runner"


class ProtocolErrorTests(RunnerTestCase):
    def test_an_unknown_tool_is_invalid_params_and_logs_nothing(self):
        body = self.mcp.post("tools/call", {"name": "nope", "arguments": {}}).json()

        self.assertEqual(body["error"]["code"], jsonrpc.INVALID_PARAMS)
        self.assertEqual(body["error"]["message"], "Unknown tool: nope")
        self.assertFalse(McpCallLog.objects.exists())

    def test_a_call_without_a_name_or_with_non_object_arguments_is_invalid_params(self):
        for params in ({"arguments": {}}, {"name": "echo", "arguments": [1]}):
            with self.subTest(params=params):
                body = self.mcp.post("tools/call", params).json()
                self.assertEqual(body["error"]["code"], jsonrpc.INVALID_PARAMS)


class OutcomeTests(RunnerTestCase):
    def test_a_read_succeeds_and_is_logged(self):
        result = self.mcp.call("echo", {"text": "hi"})

        self.assertFalse(result["isError"])
        self.assertEqual(result["structuredContent"], {"echo": {"text": "hi"}, "user": "admin@example.com"})
        call = self.last_call()
        self.assertEqual((call.status, call.tool, call.access), (Status.SUCCESS, "echo", "read"))
        self.assertEqual((call.connection, call.actor), (self.connection, self.owner))
        self.assertEqual(call.arguments, {"text": "hi"})
        self.assertEqual(call.request_ip, "127.0.0.1")
        self.assertEqual(call.client_name, "Claude")
        # A read's log keeps the result's shape, not what it read (the member's address stays out).
        self.assertEqual(call.result_summary, '{"echo": "{…}", "user": "…"}')
        self.assertEqual(call.reversibility, McpCallLog.Reversibility.NONE)
        self.assertGreaterEqual(call.duration_ms, 0)

    def test_a_tool_error_is_an_error_result_and_rolls_the_write_back(self):
        result = self.mcp.call("rename_me", {"name": "Eve", "fail": "tool"})

        self.assertTrue(result["isError"])
        self.assertEqual(result["content"][0]["text"], "That name is not allowed.")
        self.assertNotIn("structuredContent", result)
        self.assertEqual(self.first_name(), "Ada")
        self.assertFalse(McpChange.objects.exists())
        call = self.last_call()
        self.assertEqual((call.status, call.error_message), (Status.ERROR, "That name is not allowed."))

    def test_a_permission_refusal_is_logged_as_denied(self):
        result = self.mcp.call("rename_me", {"fail": "denied"})

        self.assertTrue(result["isError"])
        self.assertEqual(self.last_call().status, Status.DENIED)
        self.assertEqual(self.first_name(), "Ada")

    def test_a_crash_hides_its_details_and_leaves_no_partial_write(self):
        with self.assertLogs(RUNNER, level="ERROR") as logs:
            result = self.mcp.call("rename_me", {"name": "Eve", "fail": "crash"})

        self.assertTrue(result["isError"])
        self.assertEqual(
            result["content"][0]["text"], "The tool failed with an internal error. The change was not made."
        )
        self.assertNotIn("exploded", result["content"][0]["text"])
        self.assertIn("MCP tool rename_me failed", logs.output[0])
        self.assertEqual(self.first_name(), "Ada")
        self.assertFalse(McpChange.objects.exists())
        call = self.last_call()
        self.assertEqual((call.status, call.error_message), (Status.ERROR, "Internal error."))

    def test_a_rate_limited_call_never_runs(self):
        with patch(f"{RUNNER}.tool_call_retry_after", return_value=17) as limiter:
            result = self.mcp.call("rename_me", {"name": "Eve"})

        limiter.assert_called_once()
        self.assertEqual(limiter.call_args.args[1], "write")
        self.assertTrue(result["isError"])
        self.assertEqual(result["content"][0]["text"], "Too many calls on this connection. Try again in 17 seconds.")
        self.assertEqual(self.first_name(), "Ada")
        self.assertEqual(self.last_call().status, Status.RATE_LIMITED)

    def test_the_client_name_comes_from_the_request_meta_then_the_stored_client_info(self):
        meta = {"io.modelcontextprotocol/clientInfo": {"name": "codex", "title": "Codex"}}
        self.mcp.post("tools/call", {"name": "echo", "arguments": {}, "_meta": meta})
        self.assertEqual(self.last_call().client_name, "Codex")

        McpConnection.objects.filter(pk=self.connection.pk).update(last_client_info={"name": "claude-code"})
        self.mcp.call("echo")
        self.assertEqual(self.last_call().client_name, "claude-code")


class AccessLevelTests(RunnerTestCase):
    access_level = McpConnection.AccessLevel.READ

    def test_a_tool_above_the_grant_is_denied_and_logged(self):
        result = self.mcp.call("rename_me", {"name": "Eve"})

        self.assertTrue(result["isError"])
        self.assertIn("granted 'Read only' access, which does not cover rename_me", result["content"][0]["text"])
        self.assertEqual(self.first_name(), "Ada")
        call = self.last_call()
        self.assertEqual((call.status, call.access), (Status.DENIED, "write"))

    def test_a_read_still_runs(self):
        self.assertFalse(self.mcp.call("echo")["isError"])
