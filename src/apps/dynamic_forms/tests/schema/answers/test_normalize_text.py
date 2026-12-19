from django.test import SimpleTestCase

from apps.dynamic_forms.tests.schema.support.factories import AnswerAssertions, normalized


class ShortTextAnswerTests(AnswerAssertions, SimpleTestCase):
    def test_text_is_trimmed_and_kept_literal(self):
        item = normalized("short_text")
        self.assertEqual(self.value(item, "  <b>Solar</b>\ncar "), "<b>Solar</b> car")
        self.assertIsNone(self.value(item, "   "))
        self.assertEqual(self.messages(item, 42), ["Enter text."])
        self.assertEqual(self.messages(item, "bad\x00"), ["Remove control characters from this text."])

    def test_length_limits(self):
        item = normalized("short_text", config={"min_length": 3, "max_length": 5})
        self.assertEqual(self.value(item, "abc"), "abc")
        self.assertEqual(self.messages(item, "ab"), ["Enter at least 3 characters."])
        self.assertEqual(self.messages(item, "abcdef"), ["Enter no more than 5 characters."])
        self.assertEqual(self.messages(normalized("short_text"), "x" * 301), ["Enter no more than 300 characters."])

    def test_preset_patterns(self):
        cases = {
            "letters": (["Ana María", "Zoë"], ["R2D2", "a-b"], "Use letters and spaces only."),
            "digits": (["0042"], ["42a", "4 2", "４２"], "Use digits (0-9) only."),
            "alphanumeric": (["Room 42B"], ["A-1", "x_y"], "Use letters, digits and spaces only."),
            "no_spaces": (["user_42"], ["two words"], "Do not use spaces."),
        }
        for pattern, (valid, invalid, message) in cases.items():
            item = normalized("short_text", config={"pattern": pattern})
            for raw in valid:
                with self.subTest(pattern=pattern, raw=raw):
                    self.assertEqual(self.value(item, raw), raw)
            for raw in invalid:
                with self.subTest(pattern=pattern, raw=raw):
                    self.assertEqual(self.messages(item, raw), [message])


class ParagraphAndLineAnswerTests(AnswerAssertions, SimpleTestCase):
    def test_paragraph_keeps_line_breaks(self):
        item = normalized("paragraph", config={"min_length": 4})
        self.assertEqual(self.value(item, " Line 1\r\n\tLine 2 "), "Line 1\n\tLine 2")
        self.assertEqual(self.messages(item, "abc"), ["Enter at least 4 characters."])
        self.assertIsNone(self.value(item, "\n\n"))

    def test_single_line_identity_fields(self):
        for type_, limit in (("first_name", 150), ("organization", 255), ("job_title", 255)):
            with self.subTest(type=type_):
                item = normalized(type_)
                self.assertEqual(self.value(item, "  Ada \n Lovelace "), "Ada   Lovelace")
                self.assertEqual(self.messages(item, "x" * (limit + 1)), [f"Enter no more than {limit} characters."])
                self.assertIsNone(self.value(item, ""))


class FullNameAnswerTests(AnswerAssertions, SimpleTestCase):
    def test_structured_name(self):
        item = normalized("full_name")
        self.assertEqual(
            self.value(item, {"first": " Ada ", "middle": None, "last": "Lovelace"}),
            {"first": "Ada", "middle": "", "last": "Lovelace"},
        )
        self.assertEqual(
            self.value(item, {"first": "Ada", "middle": "King", "last": "Lovelace"}),
            {"first": "Ada", "middle": "King", "last": "Lovelace"},
        )
        self.assertIsNone(self.value(item, {"first": " ", "last": ""}))
        self.assertIsNone(self.value(item, {}))

    def test_first_and_last_are_needed_once_anything_is_entered(self):
        item = normalized("full_name")
        self.assertEqual(self.messages(item, {"first": "Ada"}), ["Enter both a first name and a last name."])
        self.assertEqual(self.messages(item, {"middle": "King"}), ["Enter both a first name and a last name."])

    def test_middle_name_settings(self):
        hidden = normalized("full_name", config={"show_middle": False})
        self.assertEqual(self.value(hidden, {"first": "A", "middle": "B", "last": "C"})["middle"], "")
        required = normalized("full_name", config={"require_middle": True})
        self.assertEqual(self.messages(required, {"first": "A", "last": "C"}), ["Enter a middle name."])

    def test_shape_and_limits(self):
        item = normalized("full_name")
        shape = "Enter the name as separate first, middle and last name parts."
        self.assertEqual(self.messages(item, "Ada Lovelace"), [shape])
        self.assertEqual(self.messages(item, {"first": "A", "last": "B", "suffix": "Jr"}), [shape])
        self.assertEqual(self.messages(item, {"first": 1, "last": "B"}), ["Enter text."])
        self.assertEqual(
            self.messages(item, {"first": "x" * 151, "last": "B"}),
            ["Each part of the name must be at most 150 characters."],
        )
        self.assertEqual(self.value(item, {"first": "A", "middle": "m" * 255, "last": "B"})["middle"], "m" * 255)
