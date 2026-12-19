"""Answer columns across versions, from item lists alone: renames, reorders, removals, type changes, same labels."""

from django.test import SimpleTestCase

from apps.dynamic_forms.services.exports.columns.keys import answer_keys
from apps.dynamic_forms.tests.helpers import layout, question


def headers(keys):
    return [key.header for key in keys]


class AnswerKeyTests(SimpleTestCase):
    def test_a_renamed_question_keeps_one_column_named_by_the_newest_version_used(self):
        v1 = [question("q_name", "short_text", "Name")]
        v2 = [question("q_name", "short_text", "Your name")]

        keys = answer_keys([(1, v1), (2, v2)], draft_items=[question("q_name", "short_text", "Applicant")])

        self.assertEqual(headers(keys), ["Your name"])
        self.assertEqual(headers(answer_keys([(1, v1)], draft_items=v2)), ["Name"])

    def test_columns_follow_the_current_draft_order(self):
        v1 = [question("q_a", "short_text", "A"), question("q_b", "short_text", "B"), question("q_c", "number", "C")]
        draft = [question("q_c", "number", "C"), question("q_a", "short_text", "A"), question("q_b", "short_text", "B")]

        self.assertEqual(headers(answer_keys([(1, v1)], draft_items=draft)), ["C", "A", "B"])

    def test_questions_removed_from_the_draft_but_still_live_follow_the_published_order(self):
        v1 = [question("q_a", "short_text", "A"), question("q_b", "short_text", "B")]
        keys = answer_keys([(1, v1)], draft_items=[question("q_b", "short_text", "B")], published_items=v1)

        self.assertEqual(headers(keys), ["B", "A"])

    def test_retired_questions_are_appended_and_marked(self):
        v1 = [question("q_old", "short_text", "Old question"), question("q_a", "short_text", "A")]
        v2 = [question("q_a", "short_text", "A")]

        keys = answer_keys([(1, v1), (2, v2)], draft_items=v2, published_items=v2)

        self.assertEqual(headers(keys), ["A", "Old question (retired)"])

    def test_an_incompatible_type_change_gets_its_own_column(self):
        v1 = [question("q_size", "short_text", "Team size")]
        v2 = [question("q_size", "number", "Team size")]

        keys = answer_keys([(1, v1), (2, v2)], draft_items=v2, published_items=v2)

        self.assertEqual(headers(keys), ["Team size", "Team size (as Short answer)"])
        self.assertEqual([(key.item_id, key.group) for key in keys], [("q_size", "number"), ("q_size", "text")])

    def test_a_compatible_type_change_shares_the_column(self):
        v1 = [question("q_bio", "short_text", "Bio")]
        v2 = [question("q_bio", "paragraph", "Bio")]

        self.assertEqual(headers(answer_keys([(1, v1), (2, v2)], draft_items=v2)), ["Bio"])

    def test_a_retired_question_with_two_types_names_each_type(self):
        v1 = [question("q_x", "short_text", "X")]
        v2 = [question("q_x", "number", "X")]

        keys = answer_keys([(1, v1), (2, v2)], draft_items=[question("q_y", "short_text", "Y")])

        self.assertEqual(headers(keys), ["X (retired, as Number)", "X (retired, as Short answer)"])

    def test_identical_labels_are_told_apart_by_question_id(self):
        items = [
            question("q_lead", "email", "Email"),
            question("q_mentor", "email", "email"),
            question("q_title", "short_text", "Title"),
        ]

        self.assertEqual(
            headers(answer_keys([(1, items)], draft_items=items)), ["Email [q_lead]", "email [q_mentor]", "Title"]
        )

    def test_layout_items_and_blank_labels(self):
        items = [layout(), question("q_blank", "short_text", "   "), question("q_name", "full_name", "Name")]

        keys = answer_keys([(1, items)], draft_items=items)

        self.assertEqual(headers(keys), ["q_blank", "Name"])
        self.assertEqual(keys[1].suffixes, ("first", "middle", "last"))

    def test_unknown_types_and_malformed_items_are_tolerated(self):
        items = [{"id": "q_gone", "type": "signature", "label": "Signature"}, "junk", None]

        keys = answer_keys([(1, items)])

        self.assertEqual(headers(keys), ["Signature (retired)"])
        self.assertEqual(keys[0].group, "unknown:signature")
