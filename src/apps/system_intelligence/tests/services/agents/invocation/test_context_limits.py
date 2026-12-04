"""Hard-limit trimming, history validation and token helpers of the agent context manager."""

from django.test import SimpleTestCase

from apps.system_intelligence.services.agents.context_manager.limits import enforce_hard_limit
from apps.system_intelligence.services.agents.context_manager.tokens import (
    estimate_text_tokens,
    trim_text_to_token_budget,
)
from apps.system_intelligence.services.agents.invocation.errors import SystemIntelligenceAgentError
from apps.system_intelligence.services.agents.invocation.history import split_history_and_current_message


def _msg(role, chars):
    return {"role": role, "content": "x" * chars}


class EnforceHardLimitTests(SimpleTestCase):
    def enforce(self, *, summary=None, action=None, recent=(), current=None, limit=10_000, minimum=0):
        return enforce_hard_limit(
            summary_message=summary,
            action_message=action,
            recent_messages=list(recent),
            current_message=current or _msg("user", 4),
            system_tokens=0,
            hard_limit=limit,
            minimum_recent_count=minimum,
        )

    def test_within_limit_keeps_everything_in_order(self):
        summary, action, recent = _msg("user", 4), _msg("user", 8), [_msg("user", 4), _msg("assistant", 4)]
        prepared, usage = self.enforce(summary=summary, action=action, recent=recent)
        self.assertEqual(prepared[:2], [summary, action])
        self.assertEqual(len(prepared), 5)
        self.assertEqual(usage, {"trimmed_messages": 0, "retained_messages": 3, "error": ""})

    def test_oldest_recent_messages_are_dropped_down_to_the_minimum(self):
        recent = [_msg("user", 400), _msg("assistant", 400), _msg("user", 400)]
        prepared, usage = self.enforce(recent=recent, limit=130, minimum=1)
        self.assertEqual(usage["trimmed_messages"], 2)
        self.assertEqual(prepared, [recent[-1], _msg("user", 4)])
        self.assertEqual(usage["error"], "")

    def test_summary_is_shrunk_before_giving_up(self):
        summary = {"role": "user", "content": "s" * 8000}
        prepared, usage = self.enforce(summary=summary, limit=500)
        self.assertLess(len(prepared[0]["content"]), 8000)
        self.assertTrue(prepared[0]["content"].startswith("[Earlier context truncated]"))
        self.assertEqual(usage["error"], "")

    def test_action_context_is_capped_at_1000_tokens(self):
        action = {"role": "user", "content": "a" * 20_000}
        prepared, usage = self.enforce(action=action, limit=1100)
        self.assertLessEqual(len(prepared[0]["content"]), 4000)
        self.assertEqual(usage["error"], "")

    def test_reports_error_when_required_context_still_does_not_fit(self):
        _prepared, usage = self.enforce(recent=[_msg("user", 4000)], current=_msg("user", 4000), limit=100, minimum=1)
        self.assertIn("too large", usage["error"])
        self.assertEqual(usage["trimmed_messages"], 0)


class HistorySplitTests(SimpleTestCase):
    def test_splits_previous_messages_and_strips_current(self):
        history = [{"role": "assistant", "content": "a"}, {"role": "user", "content": "  hi  "}]
        self.assertEqual(split_history_and_current_message(iter(history)), (history[:1], "hi"))

    def test_rejects_empty_history_non_user_tail_and_blank_message(self):
        cases = {
            "Message history is empty.": [],
            "The latest message must be a user message.": [{"role": "assistant", "content": "x"}],
            "Message cannot be empty.": [{"role": "user", "content": "   "}],
        }
        for message, history in cases.items():
            with self.subTest(message=message), self.assertRaisesMessage(SystemIntelligenceAgentError, message):
                split_history_and_current_message(history)
        with self.assertRaisesMessage(SystemIntelligenceAgentError, "Message cannot be empty."):
            split_history_and_current_message([{"role": "user", "content": None}])


class TokenHelperTests(SimpleTestCase):
    def test_estimate_text_tokens(self):
        self.assertEqual(estimate_text_tokens(""), 0)
        self.assertEqual(estimate_text_tokens("abcde"), 2)

    def test_trim_text_to_token_budget(self):
        self.assertEqual(trim_text_to_token_budget("short", 10), "short")
        self.assertEqual(trim_text_to_token_budget("abcdefghij", 2), "abcdefgh")
        self.assertEqual(trim_text_to_token_budget("abc", 0), "")
        trimmed = trim_text_to_token_budget("y" * 100, 10)
        self.assertEqual(trimmed, "[Earlier context truncated]\n" + "y" * 12)
        self.assertEqual(len(trimmed), 40)
