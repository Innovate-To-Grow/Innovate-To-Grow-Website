"""T3, T4, T6, T12: a tab with no content gets its managed columns from column A, whatever its grid width.

Before the fix gspread's ``[[]]`` for an empty tab counted as content, so the first managed column was the grid
width + 1: AA on a 26-column tab, AE on the 30-column Fall 2026 tab."""

from apps.event.services.registration_sheet_sync import inspect_registration_sheet, sync_registrations_to_sheet

from .placement_case import PlacementCase


class EmptyTabStartsAtColumnATests(PlacementCase):
    def assert_first_sync_starts_at_a1(self, grid_columns):
        self.sheet.col_count = grid_columns
        sync_registrations_to_sheet(self.event)
        expected = self.columns_from_a()
        self.assertEqual(self.bindings(), expected)
        self.assertEqual((expected["order"], expected["registration_id"]), (1, 13))
        cell_writes = [request["range"] for request in self.requests("updateCells")]
        self.assertEqual((cell_writes[0]["startColumnIndex"], cell_writes[0]["startRowIndex"]), (0, 0))
        self.assertEqual(max(write["endColumnIndex"] for write in cell_writes), 13)
        self.assertFalse([grow for grow in self.requests("appendDimension") if grow["dimension"] == "COLUMNS"])
        self.assertEqual(self.sheet.col_count, grid_columns)
        self.assertEqual((self.sheet.values[0][0], self.sheet.values[0][12]), ("Order", "Registration ID"))
        self.assertEqual((self.sheet.values[1][0], self.sheet.values[1][12]), ("1", str(self.registration.pk)))
        self.assertEqual(self.sheet.hidden, {13})

    def test_default_26_column_tab_starts_at_a1(self):
        self.assert_first_sync_starts_at_a1(26)

    def test_30_column_tab_starts_at_a1_not_ae(self):
        self.assert_first_sync_starts_at_a1(30)

    def test_preview_of_an_empty_tab_binds_from_column_a(self):
        self.sheet.col_count = 30
        preview = inspect_registration_sheet(self.event)
        self.assertEqual(
            [(column["key"], column["column"], column["action"]) for column in preview["columns"]],
            [(key, column, "bind") for key, column in self.columns_from_a().items()],
        )
        self.assertTrue(preview["can_sync"])
        self.assertFalse(self.sheet.spreadsheet.batches)

    def test_whitespace_only_cells_count_as_blank(self):
        self.sheet.col_count = 30
        self.sheet.values = [[" ", *[""] * 28, "\t"]]
        sync_registrations_to_sheet(self.event)
        self.assertEqual(self.bindings(), self.columns_from_a())
        self.assertEqual(self.sheet.values[0][0], "Order")
        self.assertEqual(self.sheet.values[0][29], "\t")
        self.assertEqual(self.sheet.values[1][0], "1")

    def test_header_row_3_on_an_empty_tab(self):
        self.config.header_row = 3
        self.config.save()
        sync_registrations_to_sheet(self.event)
        self.assertEqual(self.bindings(), self.columns_from_a())
        self.assertEqual(self.sheet.values[:2], [[], []])
        self.assertEqual((self.sheet.values[2][0], self.sheet.values[3][0]), ("Order", "1"))
