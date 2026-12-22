"""Tool results: JSON text plus ``structuredContent`` for objects; a cut result stays valid JSON and says what was
cut (R2-F-05)."""

import json

from django.test import SimpleTestCase

from apps.mcp_server.services.tools.core import results

from .base import RunnerTestCase
from .tools import BIG


class LargeResultTests(RunnerTestCase):
    def test_an_oversized_result_stays_json_and_names_the_cut_value(self):
        result = self.mcp.call("big", {"size": results.MAX_RESULT_CHARS + 1})

        text = result["content"][0]["text"]
        data = json.loads(text)  # still valid JSON: no longer cut in the middle of a value
        self.assertEqual(data["truncated_fields"], ["blob"])
        self.assertEqual(len(data["blob"].split(results.CUT_MARK)[0]), results.TEXT_STEPS[0] + 2)
        self.assertEqual(data["truncation_hint"], results.cut_hint(BIG))
        self.assertLessEqual(len(text), results.MAX_RESULT_CHARS)
        self.assertNotIn("structuredContent", result)
        self.assertFalse(result["isError"])


class ToolResultTests(SimpleTestCase):
    def test_a_cut_result_fits_claude_codes_25k_token_limit_at_2_5_chars_a_token(self):
        text = results.tool_result("x" * (results.MAX_RESULT_CHARS * 2))["content"][0]["text"]

        self.assertEqual(results.MAX_RESULT_CHARS, 60_000)
        self.assertLessEqual(len(text), 25_000 * 2.5)
        self.assertTrue(text.endswith(f" …{results.CUT_MARK}: {results.MAX_RESULT_CHARS} more characters]"))

    def test_objects_get_structured_content_with_json_safe_values(self):
        from datetime import date

        result = results.tool_result({"when": date(2026, 1, 2)})

        self.assertEqual(result["structuredContent"], {"when": "2026-01-02"})
        self.assertEqual(result["content"], [{"type": "text", "text": '{"when": "2026-01-02"}'}])

    def test_lists_and_errors_have_text_only(self):
        self.assertNotIn("structuredContent", results.tool_result([1, 2]))
        self.assertNotIn("structuredContent", results.tool_result({"a": 1}, is_error=True))

    def test_summaries_and_logged_arguments(self):
        self.assertEqual(results.summarize("abc"), "abc")
        self.assertEqual(len(results.summarize("x" * 5_000)), results.MAX_SUMMARY_CHARS)
        self.assertEqual(results.loggable_arguments(None), {})
        self.assertEqual(results.loggable_arguments({"a": 1, "token": "t"}), {"a": 1, "token": "***"})

    def test_a_read_summary_keeps_the_shape_and_identifiers_only(self):
        data = {
            "model": "authn.member",
            "pk": "42",
            "email": "someone@example.com",
            "results": [{"name": "A"}, {"name": "B"}],
            "record": {"phone": "555"},
            "count": 2,
            "has_more": False,
            "note": None,
        }

        self.assertEqual(
            results.read_summary(data),
            {
                "model": "authn.member",
                "pk": "42",
                "email": "…",
                "results": "2 item(s)",
                "record": "{…}",
                "count": 2,
                "has_more": False,
                "note": None,
            },
        )
        self.assertEqual(results.read_summary([1, 2, 3]), "3 item(s)")
        self.assertEqual(results.read_summary("Someone's name"), "…")
