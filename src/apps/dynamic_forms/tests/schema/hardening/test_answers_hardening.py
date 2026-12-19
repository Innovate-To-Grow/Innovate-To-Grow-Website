"""Review regressions: strict ASCII parsing, NANP phone numbers and email domains."""

from django.test import SimpleTestCase

from apps.dynamic_forms.services.schema.common.errors import InvalidValue
from apps.dynamic_forms.services.schema.common.values import (
    normalize_us_phone,
    parse_date,
    parse_datetime,
    parse_number,
    parse_time,
)
from apps.dynamic_forms.tests.schema.support.factories import AnswerAssertions, normalized

ARABIC_INDIC_ONE = "\u0661"
FULLWIDTH_TWO = "\uff12"


class AsciiParsingTests(SimpleTestCase):
    def test_non_ascii_digits_are_rejected(self):
        cases = (
            (parse_date, f"{FULLWIDTH_TWO}026-01-01"),
            (parse_time, f"1{ARABIC_INDIC_ONE}:00"),
            (parse_datetime, f"2026-01-0{ARABIC_INDIC_ONE}T10:00"),
            (parse_number, f"{ARABIC_INDIC_ONE}2"),
        )
        for parser, raw in cases:
            with self.subTest(parser=parser.__name__), self.assertRaises(InvalidValue):
                parser(raw)

    def test_trailing_newlines_are_still_trimmed(self):
        self.assertEqual(parse_date("2026-01-01\n").isoformat(), "2026-01-01")
        self.assertEqual(parse_time("09:30\n").isoformat(timespec="minutes"), "09:30")


class PhoneAreaCodeTests(AnswerAssertions, SimpleTestCase):
    def test_area_codes_starting_with_0_or_1_are_rejected(self):
        item = normalized("phone")
        for raw in ("1234567890", "0123456789", "+1 (123) 555-0100", "1 023 555 0100"):
            with self.subTest(raw=raw):
                self.assertEqual(
                    self.messages(item, raw),
                    ["Enter a valid US phone number (the area code cannot start with 0 or 1)."],
                )

    def test_valid_numbers_match_the_form_verification_normalizer(self):
        for raw in ("(209) 555-0100", "+12095550100", "12095550100", "209.555.0100"):
            with self.subTest(raw=raw):
                self.assertEqual(normalize_us_phone(raw), "2095550100")


class EmailDomainTests(AnswerAssertions, SimpleTestCase):
    def test_bare_localhost_addresses_are_rejected(self):
        item = normalized("email")
        for raw in ("admin@localhost", "a@LOCALHOST"):
            with self.subTest(raw=raw):
                self.assertEqual(self.messages(item, raw), ["Enter a valid email address."])
        self.assertEqual(self.value(item, "a@localhost.example.edu"), "a@localhost.example.edu")
