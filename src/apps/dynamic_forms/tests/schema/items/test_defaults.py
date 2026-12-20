from django.test import SimpleTestCase

from apps.dynamic_forms.tests.schema.support.factories import SchemaAssertions, options, question


class DefaultAnswerTests(SchemaAssertions, SimpleTestCase):
    def test_valid_defaults_are_normalized(self):
        choice_config = {"options": options("A", "B", "C")}
        cases = [
            (question("short_text", default="  Hello "), "Hello"),
            (question("paragraph", default="Line 1\r\nLine 2"), "Line 1\nLine 2"),
            (question("number", default="2.50"), 2.5),
            (question("number", default=3), 3),
            (question("single_choice", config=choice_config, default="opt_1"), "opt_1"),
            (question("dropdown", config=choice_config, default="opt_2"), "opt_2"),
            (question("checkboxes", config=choice_config, default=["opt_2", "opt_0"]), ["opt_0", "opt_2"]),
            (question("yes_no", default=False), False),
            (question("rating", default=4), 4),
            (question("linear_scale", default=1), 1),
            (question("date", default="2026-12-18"), "2026-12-18"),
            (question("time", default="09:30"), "09:30"),
        ]
        for item, expected in cases:
            with self.subTest(type=item["type"]):
                self.assertEqual(self.assertValid(item)["default"], expected)

    def test_blank_defaults_become_null(self):
        for blank in (None, "", "   ", [], {}):
            with self.subTest(default=blank):
                self.assertIsNone(self.assertValid(question("short_text", default=blank))["default"])

    def test_defaults_must_be_valid_answers(self):
        choice_config = {"options": options("A", "B")}
        cases = [
            (question("short_text", config={"max_length": 3}, default="Hello"), "Enter no more than 3 characters."),
            (question("number", config={"max": 5}, default=6), "Enter a number less than or equal to 5."),
            (question("single_choice", config=choice_config, default="opt_9"), "Select one of the available options."),
            (
                question("checkboxes", config={**choice_config, "max_selections": 1}, default=["opt_0", "opt_1"]),
                "Select only 1 option.",
            ),
            (question("yes_no", default="yes"), "Choose yes or no."),
            (question("rating", default=6), "Choose a rating from 1 to 5."),
            (
                question("date", config={"min_date": "2026-01-01"}, default="2025-12-31"),
                "Choose a date on or after 2026-01-01.",
            ),
        ]
        for item, message in cases:
            with self.subTest(type=item["type"]):
                self.assertEqual(self.item_errors(item), [f"Default answer: {message}"])

    def test_custom_error_message_does_not_hide_the_default_problem(self):
        item = question("short_text", config={"max_length": 3}, default="Hello", error_message="Too long!")
        self.assertEqual(self.item_errors(item), ["Default answer: Enter no more than 3 characters."])

    def test_types_without_defaults_reject_one(self):
        for type_, default in (("email", "a@b.edu"), ("datetime", "2026-12-18T10:00"), ("consent", True), ("url", "x")):
            with self.subTest(type=type_):
                fields = {"config": {"statement": "I agree."}} if type_ == "consent" else {}
                self.assertItemError(question(type_, default=default, **fields), "cannot have a default answer")

    def test_default_is_not_checked_when_config_is_invalid(self):
        item = question("short_text", config={"max_length": 0}, default="Hello")
        self.assertEqual(len(self.item_errors(item)), 1)

    def test_member_profile_ignores_default(self):
        item = question("organization", source="member_profile", default="ACME")
        self.assertIsNone(self.assertValid(item, access_mode="login_required")["default"])
