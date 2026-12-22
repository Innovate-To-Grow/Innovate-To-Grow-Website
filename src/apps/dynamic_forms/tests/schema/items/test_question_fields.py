from django.test import SimpleTestCase

from apps.dynamic_forms.services.schema.common.plain_text import MARKUP_MESSAGE
from apps.dynamic_forms.tests.schema.support.factories import SchemaAssertions, layout, question


class QuestionTextTests(SchemaAssertions, SimpleTestCase):
    def test_texts_are_plain_and_trimmed(self):
        item = self.assertValid(
            question(
                label="  Your   project ",
                help_text=" Line 1\r\nLine 2 ",
                placeholder=" e.g. Solar car ",
                error_message=" Please describe it. ",
                required=True,
            )
        )
        self.assertEqual(item["label"], "Your project")
        self.assertEqual(item["help_text"], "Line 1\nLine 2")
        self.assertEqual(item["placeholder"], "e.g. Solar car")
        self.assertEqual(item["error_message"], "Please describe it.")
        self.assertTrue(item["required"])

    def test_label_is_required(self):
        self.assertEqual(self.item_errors(question(label="  ")), ["Add the question text."])
        self.assertEqual(self.item_errors(question(label=None)), ["Add the question text."])

    def test_markup_is_rejected_in_every_text(self):
        for key in ("label", "help_text", "placeholder", "error_message"):
            with self.subTest(key=key):
                fields = {"label": "Question", key: "<script>alert(1)</script>"}
                messages = self.item_errors(question(**fields))
                self.assertEqual(len(messages), 1)
                self.assertIn(MARKUP_MESSAGE, messages[0])

    def test_text_limits(self):
        cases = {"label": 301, "help_text": 2001, "placeholder": 201, "error_message": 301}
        for key, length in cases.items():
            with self.subTest(key=key):
                fields = {"label": "Question", key: "x" * length}
                self.assertIn(f"at most {length - 1} characters", self.item_errors(question(**fields))[0])
        self.assertValid(question(label="x" * 300, help_text="y" * 2000, placeholder="z" * 200))

    def test_non_text_values_are_rejected(self):
        self.assertEqual(self.item_errors(question(help_text=["x"])), ["Help text must be text."])

    def test_required_must_be_boolean(self):
        self.assertEqual(self.item_errors(question(required="yes")), ["Required must be true or false."])
        self.assertFalse(self.assertValid(question(required=None))["required"])

    def test_placeholder_is_dropped_for_types_without_one(self):
        item = self.assertValid(question("yes_no", placeholder="Pick"))
        self.assertEqual(item["placeholder"], "")
        self.assertEqual(
            self.assertValid(question("dropdown", placeholder="Pick", config={"options": [{"id": "a", "label": "A"}]}))[
                "placeholder"
            ],
            "Pick",
        )


class LayoutItemTests(SchemaAssertions, SimpleTestCase):
    def test_section_and_heading_keep_title_and_text(self):
        for type_ in ("section", "heading"):
            with self.subTest(type=type_):
                item = self.assertValid(layout(type_, label=" Team ", text=" About\nyour team "))
                self.assertEqual(item, {"id": "l_test", "type": type_, "label": "Team", "text": "About\nyour team"})
        self.assertEqual(self.assertValid(layout("section"))["label"], "")

    def test_heading_needs_a_title_and_description_needs_text(self):
        self.assertEqual(self.item_errors(layout("heading")), ["Add a title."])
        self.assertEqual(self.item_errors(layout("description", label="ignored")), ["Add some text."])
        item = self.assertValid(layout("description", label="ignored", text="Read this."))
        self.assertEqual(item, {"id": "l_test", "type": "description", "label": "", "text": "Read this."})

    def test_markup_in_layout_text_is_rejected_once(self):
        self.assertEqual(self.item_errors(layout("heading", label="<h1>x</h1>")), [f"Title: {MARKUP_MESSAGE}"])
        self.assertEqual(self.item_errors(layout("description", text="<p>x</p>")), [f"Text: {MARKUP_MESSAGE}"])

    def test_divider_and_page_break_store_no_text(self):
        for type_ in ("divider", "page_break"):
            with self.subTest(type=type_):
                item = self.assertValid(layout(type_, label="<b>dropped</b>", text="dropped"))
                self.assertEqual(item, {"id": "l_test", "type": type_, "label": "", "text": ""})

    def test_unknown_layout_property(self):
        self.assertEqual(self.item_errors(layout("divider", style="red")), ['Unknown property "style".'])
