from django.test import SimpleTestCase

from apps.dynamic_forms.services.schema import SchemaError, public_items, validate_items
from apps.dynamic_forms.tests.schema.support.factories import SchemaAssertions, layout, options, question


class ItemListTests(SchemaAssertions, SimpleTestCase):
    def test_normalized_question_has_the_full_contract_shape(self):
        item = validate_items(
            [question("short_text", item_id="q_4f9a2c1b", label=" Project title ")], access_mode="public"
        )[0]
        self.assertEqual(
            item,
            {
                "id": "q_4f9a2c1b",
                "type": "short_text",
                "label": "Project title",
                "help_text": "",
                "placeholder": "",
                "required": False,
                "default": None,
                "error_message": "",
                "config": {"min_length": None, "max_length": 300, "pattern": None},
                "source": "user_input",
                "account": {"profile_field": None, "allow_inline_edit": True},
                "verification": {"mode": "none", "accept_account_verified": True},
            },
        )

    def test_items_must_be_a_list_within_limits(self):
        self.assertEqual(self.schema_errors({"items": []}), {"__all__": ["The questions must be a list."]})
        too_many = [question(item_id=f"q_{index:04d}") for index in range(201)]
        self.assertEqual(self.schema_errors(too_many), {"__all__": ["A form can have at most 200 items."]})
        self.assertEqual(validate_items([], access_mode="public"), [])

    def test_unknown_access_mode(self):
        errors = self.schema_errors([question()], access_mode="everyone")
        self.assertEqual(errors["__all__"], ["Unknown access mode."])

    def test_item_ids_follow_the_pattern(self):
        for bad_id in (None, 5, "Q_upper", "1abc", "ab", "a" * 41, "q-dash", "q space"):
            with self.subTest(item_id=bad_id):
                errors = self.schema_errors([question(item_id=bad_id)])
                self.assertIn("Item 1 has an invalid id", errors["__all__"][0])
        for good_id in ("abc", "q_4f9a2c1b", "a" * 40, "q_1"):
            with self.subTest(item_id=good_id):
                self.assertEqual(validate_items([question(item_id=good_id)], access_mode="public")[0]["id"], good_id)

    def test_items_must_be_objects_with_a_known_type(self):
        errors = self.schema_errors(["q_text", question(item_id="q_two", type_="rich_html")])
        self.assertEqual(errors["__all__"], ["Item 1 is not a valid question."])
        self.assertEqual(errors["q_two"], ["Unknown question type."])

    def test_ids_are_unique_across_questions_and_layout(self):
        errors = self.schema_errors([question(item_id="q_same"), layout("divider", item_id="q_same")])
        self.assertEqual(errors, {"q_same": ["This id is used by more than one item."]})

    def test_unknown_properties_are_rejected(self):
        errors = self.item_errors(question(onclick="alert(1)"))
        self.assertEqual(errors, ['Unknown property "onclick".'])

    def test_question_keys_on_layout_items_are_dropped(self):
        item = self.assertValid(layout("heading", label="Part 2", required=True, help_text="x", config={}))
        self.assertEqual(item, {"id": "l_test", "type": "heading", "label": "Part 2", "text": ""})


class IdReuseTests(SchemaAssertions, SimpleTestCase):
    def test_same_or_compatible_type_may_reuse_a_published_id(self):
        previous = [question("short_text", item_id="q_title"), {"id": "q_pick", "type": "single_choice"}]
        items = [
            question("paragraph", item_id="q_title"),
            question("checkboxes", item_id="q_pick", config={"options": options("A")}),
        ]
        self.assertEqual(len(validate_items(items, access_mode="public", previous_items=previous)), 2)

    def test_incompatible_type_cannot_reuse_a_published_id(self):
        previous = [question("short_text", item_id="q_title")]
        errors = self.schema_errors([question("number", item_id="q_title")], previous_items=previous)
        self.assertIn("different kind of question", errors["q_title"][0])

    def test_yes_no_and_consent_cannot_share_a_published_id(self):
        consent = question("consent", config={"statement": "Share my answers."})
        binary = question("yes_no")
        for old, new in ((binary, consent), (consent, binary)):
            with self.subTest(type=new["type"]):
                errors = self.schema_errors([new], previous_items=[old])
                self.assertIn("different kind of question", errors["q_test"][0])

    def test_layout_ids_are_not_reused_for_questions(self):
        previous = [layout("heading", item_id="q_head")]
        errors = self.schema_errors([question(item_id="q_head")], previous_items=previous)
        self.assertIn("q_head", errors)

    def test_malformed_previous_items_are_ignored(self):
        previous = ["x", {"type": "number"}, {"id": 5, "type": "number"}]
        self.assertEqual(len(validate_items([question()], access_mode="public", previous_items=previous)), 1)

    def test_ids_retired_from_the_draft_are_not_checked(self):
        previous = [question("number", item_id="q_old")]
        self.assertEqual(
            validate_items([question(item_id="q_new")], access_mode="public", previous_items=previous)[0]["id"], "q_new"
        )


class PublicItemsTests(SimpleTestCase):
    def test_public_items_are_deep_copies_without_unknown_entries(self):
        items = validate_items(
            [question("checkboxes", config={"options": options("A")}), layout("divider")], access_mode="public"
        )
        public = public_items([*items, {"id": "q_old", "type": "retired"}, "junk"])
        self.assertEqual(public, items)
        public[0]["config"]["options"][0]["label"] = "Changed"
        self.assertEqual(items[0]["config"]["options"][0]["label"], "A")
        self.assertEqual(public_items(None), [])

    def test_schema_error_is_a_value_error(self):
        self.assertTrue(issubclass(SchemaError, ValueError))
