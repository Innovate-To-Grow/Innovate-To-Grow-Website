from django.test import SimpleTestCase

from apps.dynamic_forms.services.schema import (
    REQUIRED_MESSAGE,
    AnswerError,
    NormalizedAnswer,
    is_empty,
    normalize_answer,
)
from apps.dynamic_forms.tests.schema.support.factories import AnswerAssertions, normalized


class NormalizeAnswerDispatchTests(AnswerAssertions, SimpleTestCase):
    def test_empty_values_return_none_for_every_question_type(self):
        for item in (
            normalized("short_text"),
            normalized("checkboxes", config={"options": [{"id": "a", "label": "A"}]}),
        ):
            for raw in (None, "", "  ", [], {}):
                with self.subTest(type=item["type"], raw=raw):
                    self.assertIsNone(normalize_answer(item, raw))

    def test_required_is_left_to_the_caller(self):
        item = normalized("short_text", required=True)
        self.assertIsNone(normalize_answer(item, ""))
        self.assertEqual(REQUIRED_MESSAGE, "This question is required.")

    def test_result_wraps_the_value(self):
        answer = normalize_answer(normalized("yes_no"), False)
        self.assertEqual(answer, NormalizedAnswer(False))
        self.assertIs(answer.value, False)

    def test_layout_items_take_no_answers(self):
        heading = {"id": "l_x", "type": "heading", "label": "Part", "text": ""}
        self.assertIsNone(normalize_answer(heading, None))
        self.assertEqual(self.messages(heading, "x"), ["This item does not take an answer."])

    def test_unknown_types_cannot_be_answered(self):
        self.assertEqual(self.messages({"id": "q_x", "type": "retired"}, "x"), ["This question cannot be answered."])
        self.assertEqual(self.messages({"id": "q_x"}, "x"), ["This question cannot be answered."])

    def test_custom_error_message_replaces_built_in_messages(self):
        item = normalized("number", config={"max": 5}, error_message="Pick a number up to five.")
        self.assertEqual(self.messages(item, 9), ["Pick a number up to five."])
        self.assertEqual(self.messages(normalized("number", error_message="   "), "x"), ["Enter a number."])

    def test_raw_items_with_missing_or_invalid_config_use_defaults(self):
        self.assertEqual(self.value({"id": "q_x", "type": "rating"}, 5), 5)
        self.assertEqual(
            self.messages({"id": "q_x", "type": "rating", "config": "bad"}, 6), ["Choose a rating from 1 to 5."]
        )

    def test_is_empty(self):
        for raw in (None, "", " \n", [], {}):
            self.assertTrue(is_empty(raw))
        for raw in (False, 0, "x", ["a"], {"first": ""}):
            self.assertFalse(is_empty(raw))

    def test_answer_error_is_a_value_error(self):
        self.assertTrue(issubclass(AnswerError, ValueError))
