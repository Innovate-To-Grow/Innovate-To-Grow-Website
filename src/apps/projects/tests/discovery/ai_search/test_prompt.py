"""The AI search prompt's candidate lines, and reading project ids out of whatever text the model returns."""

import uuid

from django.test import SimpleTestCase

from apps.projects.services.ai_search.candidates import SCOPE_ALL, SCOPE_PAST, AISearchCandidate
from apps.projects.services.ai_search.prompt import (
    _build_prompt,
    _candidate_line,
    _json_fragment,
    _parse_ids,
    canonical_project_ids,
)

FIRST = "6c1a5f4e-1b7d-4a3e-9a2f-2f0b1d7c9e11"
SECOND = "0d9f3a7c-5e2b-4c8d-8f1a-7b6e5d4c3b22"
LOGGER = "apps.projects.services.ai_search.prompt"


def candidate(**overrides):
    values = {
        "id": FIRST,
        "project_title": "Solar Sensor",
        "semester_label": "2025-1 Spring",
        "class_code": "CSE",
        "team_number": "7",
        "team_name": "Sun",
        "organization": "Example Farms",
        "industry": "Agriculture",
        "abstract": "",
    }
    values.update(overrides)
    return AISearchCandidate(**values)


class CandidateLineTests(SimpleTestCase):
    def test_line_without_abstract_omits_the_abstract_field(self):
        line = _candidate_line(candidate(abstract="  \n "))

        self.assertTrue(line.startswith(f"id={FIRST} | title=Solar Sensor"))
        self.assertNotIn("abstract=", line)

    def test_long_abstract_is_flattened_and_truncated(self):
        line = _candidate_line(candidate(abstract="word\n" * 200))

        abstract = line.split("abstract=", 1)[1]
        self.assertNotIn("\n", abstract)
        self.assertTrue(abstract.endswith("..."))
        self.assertLessEqual(len(abstract), 423)

    def test_abstract_at_the_limit_is_kept_whole(self):
        line = _candidate_line(candidate(abstract="a" * 420))

        self.assertTrue(line.endswith("abstract=" + "a" * 420))

    def test_prompt_names_the_scope_limit_query_and_every_candidate(self):
        candidates = [candidate(), candidate(id=SECOND, project_title="Water")]
        for scope, subject in ((SCOPE_PAST, "past Innovate to Grow projects"), (SCOPE_ALL, "this semester's")):
            with self.subTest(scope=scope):
                prompt = _build_prompt(query="solar water", candidates=candidates, limit=3, scope=scope)
                self.assertIn(subject, prompt)
                self.assertIn("Return at most 3 IDs", prompt)
                self.assertIn("Search query: solar water", prompt)
                self.assertIn(f"- id={FIRST}", prompt)
                self.assertIn(f"- id={SECOND}", prompt)


class JsonFragmentTests(SimpleTestCase):
    def test_fragment_extraction(self):
        cases = {
            ' {"ids": []} ': '{"ids": []}',
            "[1, 2]": "[1, 2]",
            'Sure! {"ids": ["a"]} Hope that helps.': '{"ids": ["a"]}',
            'Here: ["a", "b"] done': '["a", "b"]',
            "no json at all": "no json at all",
            "} backwards {": "} backwards {",
            "] backwards [": "] backwards [",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(_json_fragment(text), expected)


class ParseIdsTests(SimpleTestCase):
    def test_non_json_reply_selects_nothing_and_is_logged(self):
        with self.assertLogs(LOGGER, level="WARNING") as logs:
            self.assertEqual(_parse_ids("I could not find anything."), [])

        self.assertIn("non-JSON output", logs.output[0])

    def test_ids_are_read_from_any_known_key_or_a_bare_list(self):
        for text in (
            f'{{"ids": ["{FIRST}"]}}',
            f'{{"project_ids": ["{FIRST}"]}}',
            f'{{"results": ["{FIRST}"]}}',
            f'["{FIRST}"]',
            f'Result: {{"ids": ["{FIRST}"], "reason": "solar"}}',
        ):
            with self.subTest(text=text):
                self.assertEqual(_parse_ids(text), [FIRST])

    def test_ids_that_are_not_a_list_select_nothing(self):
        for text in ('{"ids": "' + FIRST + '"}', '{"ids": {"a": 1}}', "{}", '"text"'):
            with self.subTest(text=text):
                self.assertEqual(_parse_ids(text), [])

    def test_ids_outside_the_offered_candidates_are_dropped_and_logged(self):
        allowed = frozenset({FIRST})

        with self.assertLogs(LOGGER, level="WARNING") as logs:
            ids = _parse_ids(f'{{"ids": ["{SECOND}", "{FIRST}", "{FIRST}"]}}', allowed)

        self.assertEqual(ids, [FIRST])
        self.assertIn("dropped ids", logs.output[0])

    def test_empty_allowed_set_selects_nothing(self):
        self.assertEqual(canonical_project_ids([FIRST], frozenset()), [])

    def test_canonical_ids_accept_uuid_objects_prefixes_and_case(self):
        values = [uuid.UUID(SECOND), f"ID: {FIRST.upper()}", f" id={SECOND} ", 7, None, "<candidate UUID>"]

        self.assertEqual(canonical_project_ids(values), [SECOND, FIRST])
