"""The CSV and XLSX writers on their own: BOM, quoting, text cells, bold frozen header, widths."""

import os
import shutil
import tempfile

from django.test import SimpleTestCase

from apps.dynamic_forms.services.exports.writers.sheets import CsvSheet, XlsxSheet, column_width
from apps.dynamic_forms.tests.exports.support import read_csv, read_xlsx

ROW = ['=HYPERLINK("http://x")', "00123", "+12095550100", 7, 2.5, True, None, "multi\nline", "@cmd", "-1"]


class SheetWriterTests(SimpleTestCase):
    def setUp(self):
        self.workdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.workdir, ignore_errors=True)

    def path(self, name):
        return os.path.join(self.workdir, name)

    def test_csv_is_utf8_with_bom_and_neutralized(self):
        sheet = CsvSheet(self.path("a.csv"), ["=Header", "Naïve"])
        sheet.write_row(ROW)
        sheet.close()
        with open(self.path("a.csv"), "rb") as handle:
            rows = read_csv(handle.read())
        self.assertEqual(rows[0], ["'=Header", "Naïve"])
        self.assertEqual(
            rows[1],
            [
                '\'=HYPERLINK("http://x")',
                "00123",
                "'+12095550100",
                "7",
                "2.5",
                "Yes",
                "",
                "multi\nline",
                "'@cmd",
                "'-1",
            ],
        )

    def test_xlsx_cells_are_typed(self):
        sheet = XlsxSheet(self.path("a.xlsx"), ["Header", "Second"])
        sheet.write_row(ROW)
        sheet.close()
        with open(self.path("a.xlsx"), "rb") as handle:
            ws = read_xlsx(handle.read())
        header = ws["A1"]
        self.assertTrue(header.font.bold)
        self.assertEqual(ws.freeze_panes, "A2")
        self.assertGreaterEqual(ws.column_dimensions["A"].width, 10)
        values = [cell.value for cell in ws[2]]
        self.assertEqual(
            values,
            ['\'=HYPERLINK("http://x")', "00123", "'+12095550100", 7, 2.5, "Yes", None, "multi\nline", "'@cmd", "'-1"],
        )
        for cell in ws[2]:
            if isinstance(cell.value, str):
                self.assertEqual(cell.data_type, "s")
                self.assertEqual(cell.number_format, "@")
        self.assertEqual(ws["D2"].data_type, "n")

    def test_xlsx_error_codes_stay_literal_text(self):
        # openpyxl would store these answers as error values; an export keeps them as the text the respondent typed.
        codes = ["#N/A", "#DIV/0!", "#REF!", "#NAME?"]
        sheet = XlsxSheet(self.path("codes.xlsx"), codes)
        sheet.write_row(codes)
        sheet.close()
        with open(self.path("codes.xlsx"), "rb") as handle:
            ws = read_xlsx(handle.read())
        for row in (1, 2):
            self.assertEqual([(cell.value, cell.data_type) for cell in ws[row]], [(code, "s") for code in codes])

    def test_discard_closes_without_writing(self):
        csv_sheet = CsvSheet(self.path("b.csv"), ["A"])
        csv_sheet.discard()
        xlsx = XlsxSheet(self.path("b.xlsx"), ["A"])
        xlsx.discard()
        self.assertFalse(os.path.exists(self.path("b.xlsx")))

    def test_column_width_bounds(self):
        self.assertEqual(column_width("A"), 10)
        self.assertEqual(column_width("x" * 200), 60)
