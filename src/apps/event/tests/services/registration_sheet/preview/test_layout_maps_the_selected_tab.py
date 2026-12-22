"""The map of the selected tab: column letters, what each column holds now, the header row and the rows new
registrations go to. Positions are absolute: the first column of a tab is A."""

from copy import deepcopy

from django.test import SimpleTestCase

from apps.event.models import Question
from apps.event.services.registration_sheet_sync import (
    column_letter,
    inspect_registration_sheet,
    sync_registrations_to_sheet,
)

from .preview_case import PreviewCase, kinds

LABELS = [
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
A_TO_M = [column_letter(column) for column in range(1, 14)]


class ColumnLetterTests(SimpleTestCase):
    def test_letters_match_google_sheets(self):
        columns = (1, 13, 26, 27, 30, 31, 43, 702, 703, 18278)
        self.assertEqual(
            [column_letter(column) for column in columns], ["A", "M", "Z", "AA", "AD", "AE", "AQ", "ZZ", "AAA", "ZZZ"]
        )


class SelectedTabMapTests(PreviewCase):
    def test_empty_tab_is_mapped_from_column_a(self):
        self.sheet.col_count = 30
        layout = inspect_registration_sheet(self.event)["layout"]
        self.assertEqual(kinds(layout), [*[(letter, "new") for letter in A_TO_M], ("N–AD", "blank")])
        self.assertEqual(layout["segments"][-1]["count"], 17)
        self.assertEqual([segment["header"] for segment in layout["segments"][:13]], LABELS)
        self.assertEqual([segment["field"] for segment in layout["segments"][:13]], LABELS)
        self.assertEqual((layout["first_column"], layout["blank_before"]), ("A", 0))
        self.assertEqual((layout["warnings"], layout["notes"]), ([], []))
        self.assertEqual(layout["rows"], {"header": 1, "above": "", "existing": "", "next": 2, "added": 1, "new": "2"})
        self.assertEqual(
            layout["summary"], "1 new registration will be written to “Registrations”, row 2, columns A–M."
        )
        self.assertEqual(layout["grid"], {"rows": 100, "columns": 30})
        self.assertFalse(self.spreadsheet.batches)

    def test_column_table_and_existing_columns_carry_letters(self):
        self.sheet.values = [["Notes", "Order"]]
        preview = inspect_registration_sheet(self.event)
        self.assertEqual(
            preview["existing_columns"],
            [{"column": 1, "letter": "A", "label": "Notes"}, {"column": 2, "letter": "B", "label": "Order"}],
        )
        order = next(column for column in preview["columns"] if column["key"] == "order")
        self.assertEqual((order["column"], order["letter"]), (2, "B"))

    def test_header_row_3_leaves_rows_above_and_appends_below_it(self):
        draft = deepcopy(self.config)
        draft.header_row = 3
        layout = inspect_registration_sheet(self.event, config=draft)["layout"]
        self.assertEqual(
            layout["rows"], {"header": 3, "above": "1–2", "existing": "", "next": 4, "added": 1, "new": "4"}
        )
        self.assertEqual(layout["first_column"], "A")
        self.assertIn("row 4, columns A–M.", layout["summary"])

    def test_synced_tab_shows_its_rows_and_the_next_free_row(self):
        sync_registrations_to_sheet(self.event)
        layout = inspect_registration_sheet(self.event)["layout"]
        self.assertEqual(kinds(layout)[:13], [(letter, "keep") for letter in A_TO_M])
        # The registration has no secondary email (H) and no organization (K).
        empty = [segment["letter"] for segment in layout["segments"] if not segment["has_rows"]]
        self.assertEqual(empty, ["H", "K", "N–Z"])
        self.assertEqual(layout["rows"], {"header": 1, "above": "", "existing": "2", "next": 3, "added": 0, "new": "3"})
        self.assertEqual(
            layout["summary"], "New registrations will be written to “Registrations” from row 3, columns A–M."
        )

    def test_turned_off_field_keeps_its_column_but_is_not_written(self):
        sync_registrations_to_sheet(self.event)
        draft = deepcopy(self.config)
        draft.field_settings = {"organization": {"enabled": False}}
        layout = inspect_registration_sheet(self.event, config=draft)["layout"]
        organization = layout["segments"][10]
        self.assertEqual((organization["letter"], organization["kind"]), ("K", "paused"))
        self.assertEqual(
            (organization["header"], organization["field"], organization["written"]), (LABELS[10], LABELS[10], False)
        )
        self.assertEqual(layout["warnings"], [])
        self.assertIn("columns A–J, L–M.", layout["summary"])

    def test_renamed_label_shows_the_header_it_replaces(self):
        self.sheet.values = [["Order", "Given"]]
        draft = deepcopy(self.config)
        draft.field_settings = {"organization": {"enabled": True}, "first_name": {"label": "Given name"}}
        draft.column_mappings = {"first_name": 2}
        layout = inspect_registration_sheet(self.event, config=draft)["layout"]
        first_name = layout["segments"][1]
        self.assertEqual(
            (first_name["letter"], first_name["kind"], first_name["header"], first_name["replaces"]),
            ("B", "adopt", "Given name", "Given"),
        )

    def test_new_field_after_blank_custom_columns_is_noted(self):
        sync_registrations_to_sheet(self.event)
        question = Question.objects.create(event=self.event, text="T-shirt size")
        layout = inspect_registration_sheet(self.event)["layout"]
        self.assertEqual(kinds(layout)[13:], [("N–Z", "blank"), ("AA", "new")])
        self.assertEqual(layout["segments"][-1]["key"], f"question:{question.pk}")
        self.assertEqual(
            (layout["segments"][-1]["header"], layout["segments"][-1]["beyond_grid"]), ("T-shirt size", True)
        )
        self.assertEqual(
            layout["notes"],
            [
                "New columns would be added at AA, after 13 blank columns.",
                "The grid grows from 26 to 27 columns to fit the new columns.",
            ],
        )
        self.assertEqual(layout["warnings"], [])
