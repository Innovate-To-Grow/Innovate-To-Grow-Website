"""snapshot_answer() stores normalized values only: raw answer objects (with codes/tokens) are refused."""

from django.test import SimpleTestCase

from apps.dynamic_forms.services.answers import build_answers_snapshot, snapshot_answer
from apps.dynamic_forms.tests.schema.support.factories import layout, normalized, options


class SnapshotValueGuardTests(SimpleTestCase):
    def test_raw_verified_answer_objects_are_refused(self):
        raw = {"value": "a@b.edu", "challenge_id": "c-1", "verification_token": "secret"}
        for type_ in ("email", "phone"):
            with self.subTest(type=type_), self.assertRaises(ValueError) as ctx:
                snapshot_answer(normalized(type_), raw, verified=True, verification="form_code")
            self.assertNotIn("secret", str(ctx.exception))
            self.assertNotIn("a@b.edu", str(ctx.exception))

    def test_value_shapes_follow_the_type(self):
        choice = {"options": options("A", "B")}
        bad = (
            (normalized("short_text"), ["x"]),
            (normalized("full_name"), {"first": "A", "last": "B", "contact_id": "x"}),
            (normalized("full_name"), {"first": 1}),
            (normalized("full_name"), "Ada Lovelace"),
            (normalized("checkboxes", config=choice), "opt_0"),
            (normalized("checkboxes", config=choice), [1]),
            (normalized("file_upload"), {"upload_id": "x"}),
            (normalized("number"), True),
            (normalized("number"), "4"),
            (normalized("rating"), 4.5j),
            (normalized("yes_no"), "yes"),
            (normalized("consent", config={"statement": "I agree."}), 1),
            (normalized("email"), {"contact_id": "x"}),
        )
        for item, value in bad:
            with self.subTest(type=item["type"], value=value), self.assertRaises(ValueError):
                snapshot_answer(item, value)

    def test_normalized_values_of_every_shape_are_accepted(self):
        choice = {"options": options("A", "B")}
        good = (
            (normalized("full_name"), {"first": "Ada", "middle": "", "last": "Lovelace"}),
            (normalized("checkboxes", config=choice), ["opt_0"]),
            (normalized("number"), 2.5),
            (normalized("rating"), 4),
            (normalized("yes_no"), False),
            (normalized("consent", config={"statement": "I agree."}), True),
            (normalized("datetime"), "2026-12-18T15:00"),
        )
        for item, value in good:
            with self.subTest(type=item["type"]):
                self.assertEqual(snapshot_answer(item, value)["value"], value)

    def test_layout_items_and_unknown_sources_are_refused(self):
        with self.assertRaises(ValueError):
            snapshot_answer(layout("heading", label="Part 2"), "text")
        self.assertEqual(snapshot_answer(layout("divider"), None)["value"], None)
        with self.assertRaises(ValueError):
            snapshot_answer(normalized("short_text"), "x", source="admin_override")

    def test_retired_types_keep_their_stored_value(self):
        entry = snapshot_answer({"id": "q_old", "type": "signature", "label": "Old"}, {"svg": "..."})
        self.assertEqual(entry["value"], {"svg": "..."})

    def test_documents_refuse_raw_answers_too(self):
        items = [normalized("email", item_id="q_mail")]
        with self.assertRaises(ValueError):
            build_answers_snapshot(items, {"q_mail": {"value": "a@b.edu", "verification_token": "t"}})
