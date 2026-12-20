"""What the call log keeps: redacted arguments, the recorded change and how far a rollback can undo the call."""

from unittest.mock import patch

from apps.mcp_server.models import McpCallLog, McpChange
from apps.mcp_server.services.tools.core import results

from .base import RunnerTestCase

Reversibility = McpCallLog.Reversibility


class ArgumentLoggingTests(RunnerTestCase):
    def test_secret_looking_keys_are_masked_at_any_depth(self):
        self.mcp.call(
            "echo",
            {"text": "ok", "password": "pw", "nested": [{"api_key": "k", "note": "n"}], "auth": {"Token": "t"}},
        )

        self.assertEqual(
            self.last_call().arguments,
            {"text": "ok", "password": "***", "nested": [{"api_key": "***", "note": "n"}], "auth": {"Token": "***"}},
        )

    def test_huge_arguments_are_cut_to_a_truncated_string(self):
        self.mcp.call("echo", {"text": "y" * (results.MAX_LOGGED_ARGUMENT_CHARS + 10)})

        arguments = self.last_call().arguments
        self.assertEqual(list(arguments), ["_truncated"])
        self.assertEqual(len(arguments["_truncated"]), results.MAX_LOGGED_ARGUMENT_CHARS)

    def test_a_read_logs_the_shape_of_its_result_not_the_content(self):
        self.mcp.call("big", {"size": 5_000})

        self.assertEqual(self.last_call().result_summary, '{"blob": "…"}')

    def test_a_write_result_summary_is_capped(self):
        with patch.object(results, "MAX_SUMMARY_CHARS", 10):
            self.mcp.call("rename_me", {"name": "Evangeline"})

        self.assertEqual(self.last_call().result_summary, '{"renamed"')


class ReversibilityTests(RunnerTestCase):
    def test_a_recorded_write_is_fully_reversible(self):
        result = self.mcp.call("rename_me", {"name": "Eve"})

        self.assertEqual(result["structuredContent"], {"renamed": "Eve"})
        self.assertEqual(self.first_name(), "Eve")
        call = self.last_call()
        self.assertEqual((call.status, call.reversibility), (McpCallLog.Status.SUCCESS, Reversibility.FULL))
        self.assertTrue(call.can_roll_back)
        change = McpChange.objects.get(call=call)
        self.assertEqual(
            (change.operation, change.model_label, change.object_pk), ("update", "authn.member", str(self.owner.pk))
        )
        self.assertEqual(change.before[0]["fields"]["first_name"], "Ada")
        self.assertEqual(change.after[0]["fields"]["first_name"], "Eve")

    def test_a_write_marked_partial_is_partly_reversible(self):
        self.mcp.call("rename_me", {"partial": True})

        self.assertEqual(self.last_call().reversibility, Reversibility.PARTIAL)

    def test_a_write_with_a_side_effect_is_partly_reversible_and_names_the_effect(self):
        self.mcp.call("rename_me", {"side_effect": True})

        call = self.last_call()
        self.assertEqual((call.reversibility, call.side_effects), (Reversibility.PARTIAL, "Emailed the member."))

    def test_a_side_effect_without_a_recorded_change_is_irreversible(self):
        result = self.mcp.call("notify")

        self.assertEqual(result["content"][0]["text"], "sent")
        self.assertNotIn("structuredContent", result)
        call = self.last_call()
        self.assertEqual((call.reversibility, call.side_effects), (Reversibility.IRREVERSIBLE, "Sent an SMS."))
        self.assertFalse(call.can_roll_back)
