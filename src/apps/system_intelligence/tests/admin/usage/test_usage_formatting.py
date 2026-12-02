"""Usage-log transcript rendering: token parsing, optional parts and HTML escaping of visitor text."""

from datetime import UTC, datetime

from django.test import SimpleTestCase

from apps.system_intelligence.admin.usage.formatting import _pretty_json, _token_value, _transcript_turn, _turn_meta
from apps.system_intelligence.models import AssistantMessageLog


def _message(**fields):
    fields.setdefault("prompt", "Question?")
    fields.setdefault("status", AssistantMessageLog.STATUS_OK)
    fields.setdefault("latency_ms", 1234)
    return AssistantMessageLog(**fields)


class TokenValueTests(SimpleTestCase):
    def test_reads_ints_and_numeric_strings(self):
        self.assertEqual(_token_value({"t": 5}, "t"), 5)
        self.assertEqual(_token_value({"t": "7"}, "t"), 7)

    def test_missing_malformed_or_non_dict_usage_is_zero(self):
        for usage in (None, [], "12", {"t": None}, {"t": "abc"}, {"t": [1]}, {}):
            with self.subTest(usage=usage):
                self.assertEqual(_token_value(usage, "t"), 0)

    def test_pretty_json(self):
        self.assertEqual(_pretty_json(None), "")
        self.assertEqual(_pretty_json([]), "")
        self.assertEqual(_pretty_json({"b": 1, "a": 2}), '{\n  "a": 2,\n  "b": 1\n}')


class TurnRenderingTests(SimpleTestCase):
    def test_meta_without_model_or_timestamp(self):
        meta = _turn_meta(2, _message(token_usage={"totalTokens": 12000, "inputTokens": "x"}))
        self.assertEqual(meta, ["Turn 2", "OK", "Total: 12,000", "Input: 0", "Output: 0", "Latency: 1,234 ms"])

    def test_meta_with_model_and_timestamp(self):
        message = _message(
            model_id="model-x", status=AssistantMessageLog.STATUS_BUDGET, created_at=datetime(2026, 1, 2, tzinfo=UTC)
        )
        meta = _turn_meta(1, message)
        self.assertEqual(meta[1], "Budget exceeded")
        self.assertEqual(meta[6], "model-x")
        self.assertTrue(meta[7].startswith("2026-01-0"))

    def test_prompt_only_turn_has_no_assistant_or_results_block(self):
        html = str(_transcript_turn(1, _message(token_usage=None)))
        self.assertIn("Question?", html)
        self.assertNotIn("si-transcript-block--assistant", html)
        self.assertNotIn("Results", html)

    def test_visitor_and_model_text_is_escaped(self):
        message = _message(
            prompt="<script>alert(1)</script>\nline two",
            reply="<img src=x onerror=alert(2)>",
            results=[{"title": "<b>x</b>"}],
        )
        html = str(_transcript_turn(1, message))
        self.assertNotIn("<script>", html)
        self.assertNotIn("<img", html)
        self.assertNotIn("<b>x</b>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;<br>line two", html)
        self.assertIn("&lt;img src=x onerror=alert(2)&gt;", html)
        self.assertIn("si-transcript-block--assistant", html)
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", html)
