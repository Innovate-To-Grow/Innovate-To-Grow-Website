"""The preview warns in plain words whenever the managed columns would not start at column A, or a tab not managed yet
would get them split by blank columns, and marks the blank columns before them."""

from apps.event.services.registration_sheet_sync import inspect_registration_sheet, sync_registrations_to_sheet

from .preview_case import PreviewCase, kinds

HEADERS = [
    "Order",
    "First Name",
    "Last Name",
    "Phone",
    "When Started",
    "Last Updated",
    "Membership Primary",
    "Membership Secondary",
    "Ticket Type",
    "Ticket Code",
    "Organization",
    "Registration Status",
    "Registration ID",
]


class NotAtColumnAWarningTests(PreviewCase):
    def test_title_in_row_1_warns_that_sync_would_start_at_ae(self):
        self.sheet.col_count = 30
        self.sheet.values = [["Fall 2026 registrations"]]
        layout = inspect_registration_sheet(self.event)["layout"]
        self.assertEqual(
            layout["warnings"],
            [
                "Sync would start at AE — 29 blank columns before it. To start at column A, clear the tab's other "
                "cells, use an empty tab, or set a Sheet column for each field."
            ],
        )
        self.assertEqual((layout["first_column"], layout["blank_before"]), ("AE", 29))
        self.assertEqual(kinds(layout)[:3], [("A", "other"), ("B–AD", "blank"), ("AE", "new")])
        self.assertEqual((layout["segments"][1]["gap"], layout["segments"][1]["count"]), (True, 29))
        self.assertFalse(layout["segments"][0]["gap"])
        self.assertTrue(all(segment["beyond_grid"] for segment in layout["segments"][2:]))
        self.assertEqual(layout["notes"], ["The grid grows from 30 to 43 columns to fit the new columns."])
        self.assertEqual(
            layout["summary"], "1 new registration will be written to “Registrations”, row 2, columns AE–AQ."
        )
        self.assertFalse(self.spreadsheet.batches)

    def test_managed_columns_at_ae_warn_and_say_how_to_move_them(self):
        """The Fall 2026 layout: managed AE-AQ, A:AD empty."""
        self.sheet.col_count = 30
        self.sheet.values = [["Fall 2026 registrations"]]
        sync_registrations_to_sheet(self.event)
        self.sheet.values[0][0] = ""
        layout = inspect_registration_sheet(self.event)["layout"]
        self.assertEqual(
            layout["warnings"],
            [
                "Managed columns start at AE — 30 blank columns before them. To move them to column A, set the "
                "timing to Manual only, delete those whole columns in Google Sheets and preview again; never cut and "
                "paste the cells."
            ],
        )
        self.assertEqual((layout["first_column"], layout["blank_before"]), ("AE", 30))
        self.assertEqual(kinds(layout)[:2], [("A–AD", "blank"), ("AE", "keep")])
        self.assertEqual((layout["rows"]["existing"], layout["rows"]["next"]), ("2", 3))
        self.assertEqual(layout["notes"], [])

    def test_adopted_header_after_other_content_warns_that_sync_starts_later(self):
        self.sheet.values = [["Notes", *HEADERS]]
        preview = inspect_registration_sheet(self.event)
        layout = preview["layout"]
        self.assertEqual(
            layout["warnings"], ["Sync would start at B, not A: column A holds other content, left as it is."]
        )
        self.assertEqual(kinds(layout)[:2], [("A", "other"), ("B", "adopt")])
        self.assertEqual(kinds(layout)[-1], ("O–Z", "blank"))
        self.assertEqual((layout["first_column"], layout["blank_before"]), ("B", 0))
        self.assertEqual(preview["counts"]["header_changes"], 0)

    def test_managed_columns_after_other_content_are_a_note_not_a_warning(self):
        self.sheet.values = [["Notes", "Owner", *HEADERS]]
        sync_registrations_to_sheet(self.event)
        layout = inspect_registration_sheet(self.event)["layout"]
        self.assertEqual(layout["warnings"], [])
        self.assertEqual(
            layout["notes"], ["Managed columns start at C; columns A–B hold other content, left as it is."]
        )

    def test_many_unrelated_columns_are_drawn_as_one_span(self):
        self.sheet.values = [[f"Column {number}" for number in range(1, 16)]]
        layout = inspect_registration_sheet(self.event)["layout"]
        self.assertEqual(kinds(layout)[:3], [("A–O", "other"), ("P–Z", "blank"), ("AA", "new")])
        self.assertEqual(layout["segments"][0]["count"], 15)
        self.assertTrue(layout["segments"][0]["header"].startswith("Column 1, Column 2, Column 3"))
        self.assertTrue(layout["warnings"][0].startswith("Sync would start at AA — 11 blank columns before it."))

    def test_columns_split_by_blank_columns_on_a_new_tab_are_a_warning(self):
        """Order and First Name are found at A–B, so the sync starts at A, but the 11 other fields go after the grid."""
        self.sheet.values = [["Order", "First Name"]]
        layout = inspect_registration_sheet(self.event)["layout"]
        self.assertEqual(kinds(layout)[:4], [("A", "adopt"), ("B", "adopt"), ("C–Z", "blank"), ("AA", "new")])
        self.assertEqual(
            layout["warnings"],
            [
                "11 columns would still be added at AA, after 24 blank columns. To keep the columns together, set a "
                "Sheet column for each field, or use an empty tab."
            ],
        )
        self.assertEqual(layout["notes"], ["The grid grows from 26 to 37 columns to fit the new columns."])
        self.assertIn("columns A–B, AA–AK.", layout["summary"])

    def test_two_blank_columns_stay_separate_columns(self):
        self.sheet.values = [["Notes", "", "", *HEADERS]]
        layout = inspect_registration_sheet(self.event)["layout"]
        self.assertEqual(kinds(layout)[:4], [("A", "other"), ("B", "blank"), ("C", "blank"), ("D", "adopt")])
        self.assertEqual(layout["blank_before"], 2)
        self.assertTrue(layout["warnings"][0].startswith("Sync would start at D — 2 blank columns before it."))
