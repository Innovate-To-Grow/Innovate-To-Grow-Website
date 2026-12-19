"""CSV and XLSX exports end to end: formula safety, leading zeros, typed cells, the dated file name."""

import datetime
from unittest.mock import patch

from apps.dynamic_forms.tests.exports.support import ExportTestCase, publish_items, read_csv, read_xlsx, respond
from apps.dynamic_forms.tests.helpers import question

INJECTIONS = ["=1+2", "+1 (209) 555-0100", "-5", "@SUM(A1:A2)", "\t=tab", " =spaced"]
# 06:30 UTC on Dec 19 is still Dec 18 in Merced.
FROZEN = datetime.datetime(2026, 12, 19, 6, 30, tzinfo=datetime.UTC)


class SpreadsheetExportTests(ExportTestCase):
    def setUp(self):
        super().setUp()
        self.version = publish_items(
            self.form,
            [
                question("q_title", "short_text", "=Title"),
                question("q_zip", "short_text", "ZIP code"),
                question("q_phone", "phone", "Phone"),
                question("q_count", "number", "Team size"),
                question("q_ok", "yes_no", "Agree"),
            ],
        )
        self.rows = [
            respond(
                self.form,
                self.version,
                {"q_title": text, "q_zip": "02134", "q_phone": "2095550100", "q_count": 4, "q_ok": True},
                extras={"q_phone": {"verified": True, "verification": "form_code"}},
            )
            for text in INJECTIONS
        ]

    def test_csv(self):
        with patch("django.utils.timezone.now", return_value=FROZEN):
            export, content = self.build("csv")

        self.assertEqual(export.filename, "Project-Proposal-2026-12-18.csv")
        rows = read_csv(content)
        header = rows[0]
        self.assertEqual(header[9:], ["'=Title", "ZIP code", "Phone", "Phone — verified", "Team size", "Agree"])
        titles = [row[9] for row in rows[1:]]
        self.assertEqual(titles, [f"'{text}" for text in INJECTIONS])
        for row in rows[1:]:
            self.assertEqual(row[10:], ["02134", "(209) 555-0100", "Yes", "4", "Yes"])
        self.assertEqual([row[1] for row in rows[1:]], ["1", "2", "3", "4", "5", "6"])
        self.assertEqual(rows[1][0], str(self.rows[0].pk))
        self.assertEqual((export.processed, export.total, export.omissions), (6, 6, []))

    def test_xlsx(self):
        export, content = self.build("xlsx")

        self.assertRegex(export.filename, r"^Project-Proposal-\d{4}-\d\d-\d\d\.xlsx$")
        sheet = read_xlsx(content)
        self.assertEqual(sheet.freeze_panes, "A2")
        self.assertTrue(all(cell.font.bold for cell in sheet[1]))
        self.assertEqual(sheet.cell(1, 10).value, "'=Title")
        for index, text in enumerate(INJECTIONS, start=2):
            title = sheet.cell(index, 10)
            self.assertEqual((title.value, title.data_type), (f"'{text}", "s"))
            zip_code, phone, count = sheet.cell(index, 11), sheet.cell(index, 12), sheet.cell(index, 14)
            self.assertEqual((zip_code.value, zip_code.data_type, zip_code.number_format), ("02134", "s", "@"))
            self.assertEqual((phone.value, phone.data_type), ("(209) 555-0100", "s"))
            self.assertEqual((count.value, count.data_type), (4, "n"))
            self.assertEqual(sheet.cell(index, 2).value, index - 1)
        self.assertEqual(sheet.max_row, 7)

    def test_control_characters_never_break_the_workbook(self):
        respond(self.form, self.version, {"q_title": "bell\x07 and nul"})
        respond(self.form, self.version, {"q_title": "x" * 5000})

        export, content = self.build("xlsx")

        self.assertEqual(export.status, "completed")
        sheet = read_xlsx(content)
        self.assertEqual(sheet.cell(8, 10).value, "bell and nul")
