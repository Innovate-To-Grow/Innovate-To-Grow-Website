from datetime import date, datetime, time
from decimal import Decimal

from django.test import SimpleTestCase

from apps.dynamic_forms.services.schema.common.errors import AnswerError, ErrorBag, InvalidValue, SchemaError
from apps.dynamic_forms.services.schema.common.values import (
    decimal_places,
    format_number,
    format_us_phone,
    is_int,
    iso_date,
    iso_datetime,
    iso_time,
    normalize_us_phone,
    number_to_json,
    parse_date,
    parse_datetime,
    parse_number,
    parse_time,
    us_phone_e164,
)


class ParserTests(SimpleTestCase):
    def test_is_int_excludes_bool(self):
        self.assertTrue(is_int(3))
        self.assertFalse(is_int(True))
        self.assertFalse(is_int(3.0))

    def test_dates(self):
        self.assertEqual(parse_date(" 2026-02-28 "), date(2026, 2, 28))
        self.assertEqual(iso_date(date(1, 1, 1)), "0001-01-01")
        for bad in ("2026-02-30", "2026-2-1", "26-01-01", "2026/01/01", None, 20260101, "0000-01-01"):
            with self.subTest(value=bad), self.assertRaises(InvalidValue):
                parse_date(bad)

    def test_times(self):
        self.assertEqual(parse_time("23:59"), time(23, 59))
        self.assertEqual(iso_time(time(9, 5)), "09:05")
        for bad in ("24:00", "9:00", "09:60", "09:00:00", None):
            with self.subTest(value=bad), self.assertRaises(InvalidValue):
                parse_time(bad)

    def test_datetimes(self):
        self.assertEqual(parse_datetime("2026-12-18T15:00"), datetime(2026, 12, 18, 15, 0))
        self.assertEqual(iso_datetime(datetime(2026, 1, 2, 3, 4)), "2026-01-02T03:04")
        for bad in ("2026-12-18 15:00", "2026-02-30T10:00", "2026-12-18T15:00Z", "2026-12-18T15:00:00", 5):
            with self.subTest(value=bad), self.assertRaises(InvalidValue):
                parse_datetime(bad)

    def test_numbers(self):
        self.assertEqual(parse_number(3), Decimal(3))
        self.assertEqual(parse_number(2.5), Decimal("2.5"))
        self.assertEqual(parse_number(" -1.25 "), Decimal("-1.25"))
        self.assertEqual(parse_number(".5"), Decimal("0.5"))
        self.assertEqual(parse_number("1e3"), Decimal("1000"))
        for bad in (True, None, float("nan"), float("inf"), "abc", "1,000", "", [], "NaN", "Infinity", 10**16, "1e20"):
            with self.subTest(value=bad), self.assertRaises(InvalidValue):
                parse_number(bad)

    def test_number_helpers(self):
        self.assertEqual(number_to_json(Decimal("4.0")), 4)
        self.assertIsInstance(number_to_json(Decimal("4.0")), int)
        self.assertEqual(number_to_json(Decimal("4.25")), 4.25)
        self.assertEqual(decimal_places(Decimal("1.50")), 1)
        self.assertEqual(decimal_places(Decimal("100")), 0)
        self.assertEqual(decimal_places(Decimal("0.001")), 3)
        self.assertEqual(format_number(12), "12")
        self.assertEqual(format_number(0.00001), "0.00001")
        self.assertEqual(format_number(12.0), "12")
        self.assertEqual(format_number(2.5), "2.5")
        self.assertEqual(format_number(1e16), "10000000000000000")

    def test_us_phone(self):
        for raw in ("(209) 555-0100", "209.555.0100", "+1 209 555 0100", "12095550100", "2095550100"):
            with self.subTest(raw=raw):
                self.assertEqual(normalize_us_phone(raw), "2095550100")
        for bad in (2095550100, "209-555-010", "+44 20 7946 0958", "209555010a", "２０９５５５０１００", "22095550100"):
            with self.subTest(raw=bad), self.assertRaises(InvalidValue):
                normalize_us_phone(bad)
        self.assertEqual(format_us_phone("2095550100"), "(209) 555-0100")
        self.assertEqual(format_us_phone("123"), "123")
        self.assertEqual(format_us_phone(None), "")
        self.assertEqual(us_phone_e164("2095550100"), "+12095550100")


class ErrorTests(SimpleTestCase):
    def test_schema_error_copies_messages(self):
        error = SchemaError({"q_a": ("one",)})
        self.assertEqual(error.errors, {"q_a": ["one"]})
        self.assertEqual(str(error), "The form definition is not valid.")

    def test_answer_error_accepts_text_or_list(self):
        self.assertEqual(AnswerError("Bad.").messages, ["Bad."])
        self.assertEqual(AnswerError(["A.", "B."]).messages, ["A.", "B."])
        self.assertEqual(str(AnswerError(["A.", "B."])), "A. B.")

    def test_error_bag(self):
        bag = ErrorBag()
        self.assertFalse(bag)
        bag.raise_if_any()
        bag.add("x", "one")
        bag.extend("x", ["one", "two"])
        self.assertTrue(bag)
        with self.assertRaises(SchemaError) as ctx:
            bag.raise_if_any()
        self.assertEqual(ctx.exception.errors, {"x": ["one", "two"]})
