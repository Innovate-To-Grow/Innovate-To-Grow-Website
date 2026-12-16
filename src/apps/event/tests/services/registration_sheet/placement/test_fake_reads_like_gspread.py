"""T1: the in-memory worksheet returns values in the shape real gspread returns them from Google."""

from django.test import SimpleTestCase

from apps.event.tests.services.registration_sheet.managed.sheet_fakes import FakeWorksheet


class FakeReadsLikeGspreadTests(SimpleTestCase):
    def test_tab_without_values_reads_as_one_empty_row(self):
        self.assertEqual(FakeWorksheet().get_all_values(), [[]])
        self.assertEqual(FakeWorksheet([["", ""], [], [""]]).get_all_values(), [[]])

    def test_trailing_empty_cells_and_rows_are_omitted(self):
        sheet = FakeWorksheet([["Order", "", ""], [], ["", "x", ""], ["", ""], []])
        self.assertEqual(sheet.get_all_values(), [["Order"], [], ["", "x"]])

    def test_whitespace_cells_are_values(self):
        sheet = FakeWorksheet([[" "], [], ["", "\t"]])
        self.assertEqual(sheet.get_all_values(), [[" "], [], ["", "\t"]])

    def test_reading_never_changes_the_stored_cells(self):
        sheet = FakeWorksheet([["Order", ""], [""]])
        sheet.get_all_values().append(["changed"])
        self.assertEqual(sheet.values, [["Order", ""], [""]])

    def test_added_worksheet_reads_as_one_empty_row(self):
        sheet = FakeWorksheet([["Existing"]])
        created = sheet.spreadsheet.add_worksheet(title="Registrations new", rows=100, cols=26)
        self.assertEqual(created.get_all_values(), [[]])
