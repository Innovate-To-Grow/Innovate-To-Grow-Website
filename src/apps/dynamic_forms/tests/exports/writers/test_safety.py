"""Every exported value is literal data: formulas neutralized, control characters removed, long text truncated."""

from decimal import Decimal

from django.test import SimpleTestCase

from apps.dynamic_forms.services.exports.writers.safety import MAX_CELL_CHARS, cell_value, neutralize, sheet_text


class FormulaSafetyTests(SimpleTestCase):
    def test_formula_triggers_are_prefixed_with_a_quote(self):
        for text in ("=1+1", "+15551234", "-2", "@SUM(A1)", "\t=x", "\r=x", '  =HYPERLINK("x")', "\n-1"):
            with self.subTest(text=text):
                self.assertEqual(neutralize(text), f"'{text}")

    def test_ordinary_text_is_unchanged(self):
        for text in ("Solar team", "a=b", "00123", "(209) 555-0100", "", "e-mail"):
            with self.subTest(text=text):
                self.assertEqual(neutralize(text), text)

    def test_sheet_text_strips_control_characters_and_truncates(self):
        self.assertEqual(sheet_text("bad\x00\x07value"), "badvalue")
        self.assertEqual(sheet_text(None), "")
        long = sheet_text("x" * (MAX_CELL_CHARS + 50))
        self.assertEqual(len(long), MAX_CELL_CHARS)
        self.assertTrue(long.endswith("[truncated]"))
        self.assertEqual(sheet_text("\x01=cmd"), "'=cmd")

    def test_cell_values_keep_numbers_and_spell_booleans(self):
        self.assertEqual(cell_value(42), 42)
        self.assertEqual(cell_value(-3.5), -3.5)
        self.assertEqual(cell_value(Decimal("1.25")), Decimal("1.25"))
        self.assertEqual(cell_value(float("nan")), "nan")
        self.assertEqual(cell_value(float("-inf")), "'-inf")
        self.assertEqual(cell_value(True), "Yes")
        self.assertEqual(cell_value(False), "No")
        self.assertEqual(cell_value("0042"), "0042")
