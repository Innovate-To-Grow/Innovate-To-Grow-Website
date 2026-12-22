"""T5: "Review new worksheet" fills the tab it adds from column A and keeps its 26-column grid.

Before the fix the added tab read as ``[[]]``, so its managed columns started at AA and the grid grew past them."""

from copy import deepcopy

from apps.event.services.registration_sheet_sync import create_registration_worksheet, inspect_registration_sheet

from .placement_case import PlacementCase


class NewWorksheetStartsAtColumnATests(PlacementCase):
    def test_new_worksheet_binds_from_column_a_and_keeps_its_grid(self):
        self.sheet.values = [["Unknown legacy header"], ["Do not erase"]]
        original = deepcopy(self.sheet.values)
        preview = inspect_registration_sheet(self.event)
        new_gid = create_registration_worksheet(self.event, expected_fingerprint=preview["fingerprint"])
        created = self.sheet.spreadsheet.sheets[new_gid]
        self.assertEqual(self.bindings(created), self.columns_from_a())
        self.assertEqual(created.col_count, 26)
        self.assertFalse(self.requests("appendDimension"))
        first_write = self.requests("updateCells")[0]["range"]
        self.assertEqual((first_write["sheetId"], first_write["startColumnIndex"]), (new_gid, 0))
        self.assertEqual((created.values[0][0], created.values[1][0]), ("Order", "1"))
        self.assertEqual(created.values[1][12], str(self.registration.pk))
        self.assertEqual(self.sheet.values, original)
