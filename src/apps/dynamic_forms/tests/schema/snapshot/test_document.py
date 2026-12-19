from django.test import SimpleTestCase

from apps.dynamic_forms.services.answers import (
    GUEST_LABEL,
    SNAPSHOT_FORMAT,
    answers_from_document,
    build_answers_snapshot,
    build_snapshot_document,
    document_entries,
    empty_snapshot_document,
    entries_by_id,
    respondent_name,
    search_text,
    snapshot_files,
    snapshot_upload_ids,
)
from apps.dynamic_forms.services.schema import normalize_answer, validate_items
from apps.dynamic_forms.tests.schema.support.factories import layout, options, question


def form_items():
    return validate_items(
        [
            question("full_name", item_id="q_name", label="Name"),
            layout("page_break", item_id="l_page"),
            question("email", item_id="q_email", label="Email", verification={"mode": "required"}),
            question("checkboxes", item_id="q_topics", label="Topics", config={"options": options("AI", "Energy")}),
            question("short_text", item_id="q_note", label="Note"),
        ],
        access_mode="public",
    )


class SnapshotDocumentTests(SimpleTestCase):
    def test_build_answers_snapshot_covers_every_question_in_order(self):
        items = form_items()
        values = {
            "q_name": normalize_answer(items[0], {"first": "Ada", "last": "Lovelace"}),
            "q_email": "ada@example.edu",
            "q_topics": ["opt_1"],
            "l_page": "ignored",
        }
        extras = {"q_email": {"verified": True, "verification": "form_code"}}
        document = build_answers_snapshot(items, values, extras)
        self.assertEqual(document["format"], SNAPSHOT_FORMAT)
        self.assertEqual([entry["id"] for entry in document["items"]], ["q_name", "q_email", "q_topics", "q_note"])
        self.assertEqual(document["items"][1]["verification"], "form_code")
        self.assertEqual(document["items"][2]["labels"], ["Energy"])
        self.assertEqual(document["items"][3], {**document["items"][3], "value": None, "display": ""})
        self.assertEqual(build_answers_snapshot(None, {})["items"], [])

    def test_document_helpers(self):
        document = build_answers_snapshot(form_items(), {"q_note": "Hi", "q_topics": ["opt_0"]})
        self.assertEqual(answers_from_document(document), {"q_topics": ["opt_0"], "q_note": "Hi"})
        self.assertEqual(set(entries_by_id(document)), {"q_name", "q_email", "q_topics", "q_note"})
        self.assertEqual(search_text(document), "AI\nHi")
        self.assertEqual(empty_snapshot_document(), {"format": 1, "items": []})
        self.assertEqual(build_snapshot_document([{"id": "q_a"}]), {"format": 1, "items": [{"id": "q_a"}]})

    def test_malformed_documents_are_empty(self):
        for document in (None, [], {"items": "x"}, {"format": 1}):
            with self.subTest(document=document):
                self.assertEqual(document_entries(document), [])
        mixed = {"format": 1, "items": ["x", {"value": 1}, {"id": 5}, {"id": "q_a", "value": 2}]}
        self.assertEqual(document_entries(mixed), [{"id": "q_a", "value": 2}])


class RespondentNameTests(SimpleTestCase):
    def test_full_name_answer_wins(self):
        document = build_answers_snapshot(form_items(), {"q_name": {"first": "Ada", "middle": "", "last": "Lovelace"}})
        self.assertEqual(respondent_name(document), "Ada Lovelace")

    def test_first_and_last_name_answers(self):
        items = validate_items(
            [
                question("full_name", item_id="q_team", label="Teammate"),
                question("last_name", item_id="q_last"),
                question("first_name", item_id="q_first"),
                question("first_name", item_id="q_first_2"),
            ],
            access_mode="public",
        )
        document = build_answers_snapshot(items, {"q_first": "Ada", "q_first_2": "Other", "q_last": "Lovelace"})
        self.assertEqual(respondent_name(document), "Ada Lovelace")
        only_last = build_answers_snapshot(items, {"q_last": "Lovelace"})
        self.assertEqual(respondent_name(only_last), "Lovelace")

    def test_guest_fallback(self):
        self.assertEqual(respondent_name(build_answers_snapshot(form_items(), {})), GUEST_LABEL)
        self.assertEqual(respondent_name(None, default="Anonymous"), "Anonymous")
        blank_name = {"items": [{"id": "q_n", "type": "full_name", "value": {}, "display": " "}]}
        self.assertEqual(respondent_name(blank_name), "Guest")


class SnapshotFilesTests(SimpleTestCase):
    def test_only_the_files_of_answered_file_questions(self):
        meta = {"upload_id": "u1", "name": "Plan.pdf", "size": 9, "content_type": "application/pdf", "path": "x"}
        document = {
            "items": [
                {"id": "q_files", "type": "file_upload", "value": ["u1"], "files": [meta, {"name": "no id"}, "bad"]},
                {"id": "q_old", "type": "file_upload", "value": ["u2", ""]},
                {"id": "q_none", "type": "file_upload", "value": None, "files": [meta]},
                {"id": "q_text", "type": "short_text", "value": "u3"},
            ]
        }
        plan = {"upload_id": "u1", "name": "Plan.pdf", "size": 9, "content_type": "application/pdf"}
        self.assertEqual(snapshot_files(document), {"q_files": [plan], "q_old": []})
        self.assertEqual(snapshot_upload_ids(document), {"u1", "u2"})
        self.assertEqual((snapshot_files(None), snapshot_upload_ids("bad")), ({}, set()))
