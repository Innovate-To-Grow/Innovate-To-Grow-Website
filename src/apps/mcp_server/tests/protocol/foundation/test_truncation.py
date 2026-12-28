"""A result over the size limit is cut inside, never in the middle of the JSON (R2-F-05 a): long texts first, then long
lists, each cut value named in ``truncated_fields``, with what to do about it in ``truncation_hint`` (R2-F-05 b)."""

import json

from django.test import SimpleTestCase

from apps.mcp_server.services.tools import all_tools
from apps.mcp_server.services.tools.core import WRITE, Tool
from apps.mcp_server.services.tools.core.results import (
    CUT_HINTS,
    CUT_MARK,
    LIST_STEPS,
    MAX_LISTED_CUTS,
    MAX_RESULT_CHARS,
    TEXT_STEPS,
    cut_hint,
    fit,
    tool_result,
)


def handler(ctx, arguments):
    return {}


class FitTests(SimpleTestCase):
    def test_a_long_text_is_cut_at_the_first_length_that_fits(self):
        result = fit({"id": "7", "body": "x" * 70_000, "title": "Short"}, "Hint.")

        self.assertEqual(result["truncated_fields"], ["body"])
        self.assertEqual(result["body"], "x" * TEXT_STEPS[0] + f" …{CUT_MARK}: 50000 more characters]")
        self.assertEqual((result["id"], result["title"], result["truncation_hint"]), ("7", "Short", "Hint."))

    def test_many_shorter_texts_are_cut_shorter_and_each_is_named(self):
        rows = [{"pk": index, "body": "y" * 3_000} for index in range(40)]

        result = fit({"rows": rows})

        self.assertEqual(result["truncated_fields"], [f"rows[{index}].body" for index in range(40)])
        self.assertEqual([row["pk"] for row in result["rows"]], list(range(40)))
        self.assertTrue(all(row["body"].startswith("y" * TEXT_STEPS[2] + " …") for row in result["rows"]))
        self.assertLessEqual(len(json.dumps(result, ensure_ascii=False)), MAX_RESULT_CHARS)

    def test_a_long_list_is_shortened_when_cutting_texts_is_not_enough(self):
        rows = [{"pk": index, "name": "z" * 150} for index in range(2_000)]

        result = fit({"count": 2_000, "results": rows})

        self.assertEqual(result["truncated_fields"], [f"results (the first {LIST_STEPS[0]} of 2000 items)"])
        self.assertEqual(result["results"], rows[: LIST_STEPS[0]])
        self.assertEqual(result["count"], 2_000)

    def test_at_most_fifty_cut_values_are_named(self):
        result = fit({f"field{index}": "w" * 25_000 for index in range(60)})

        self.assertEqual(len(result["truncated_fields"]), MAX_LISTED_CUTS + 1)
        self.assertEqual(result["truncated_fields"][-1], "… and 10 more")

    def test_a_result_that_cannot_fit_says_so_and_is_never_cut_mid_json(self):
        result = fit({f"key{index}": index for index in range(10_000)}, "Hint.")

        self.assertEqual(
            result,
            {"truncated_fields": ["(the whole result)"], "truncation_hint": "The result is too large to show. Hint."},
        )

    def test_a_list_result_is_wrapped_so_it_can_say_what_was_cut(self):
        result = tool_result(list(range(30_000)), hint="Hint.")

        data = json.loads(result["content"][0]["text"])
        self.assertEqual(data["result"], list(range(LIST_STEPS[0])))
        self.assertEqual(data["truncated_fields"], ["(list) (the first 50 of 30000 items)"])
        self.assertEqual(data["truncation_hint"], "Hint.")
        self.assertNotIn("structuredContent", result)

    def test_earlier_omissions_survive_even_when_no_shortened_result_fits(self):
        data = fit({f"key{index}": index for index in range(10_000)}, "Read it again.", omitted=("page.blocks",))

        self.assertEqual(data["truncated_fields"], ["page.blocks", "(the whole result)"])
        self.assertIn("Read it again.", data["truncation_hint"])

    def test_non_cms_results_can_still_show_a_nested_list_prefix(self):
        items = list(range(30000))
        data = fit({"rows": [{"items": items}]})

        self.assertEqual(data["rows"][0]["items"], items[:50])
        self.assertEqual(data["truncated_fields"], ["rows[0].items (the first 50 of 30000 items)"])


class CutHintTests(SimpleTestCase):
    def test_a_read_says_what_was_cut_what_to_do_instead_and_never_to_write_it_back(self):
        hint = cut_hint(Tool("search_records", "Search", "Searches.", handler))

        self.assertTrue(hint.startswith("The answer was too long, so the values listed in truncated_fields are cut."))
        self.assertIn(CUT_HINTS["search_records"], hint)
        self.assertTrue(hint.endswith("Never send a cut value back in a write: it is refused."))

    def test_a_write_says_the_call_ran(self):
        hint = cut_hint(Tool("some_write", "Write", "Writes.", handler, access=WRITE))

        self.assertEqual(
            hint,
            "The call ran; only its answer was too long, so the values listed in truncated_fields are cut. Never send "
            "a cut value back in a write: it is refused.",
        )

    def test_every_per_tool_hint_names_a_registered_tool(self):
        self.assertLessEqual(set(CUT_HINTS), {tool.name for tool in all_tools()})
