"""The table editor's canvas: the tab's first rows, the planned column of every field, the next free row, and
whether the table can still be placed; and the layout no longer warns about a start staff chose themselves."""

from copy import deepcopy

from apps.event.services.registration_sheet_sync import inspect_registration_sheet, sync_registrations_to_sheet
from apps.event.services.registration_sheet_sync.preview import canvas as canvas_module

from .preview_case import PreviewCase


class CanvasTests(PreviewCase):
    def canvas(self, config=None):
        return inspect_registration_sheet(self.event, config=config)["canvas"]

    def placed(self, header_row, start):
        """A draft config with every enabled field mapped side by side from ``start``, as the editor fills it in."""
        draft = deepcopy(self.config)
        draft.header_row = header_row
        keys = [field["key"] for field in self.canvas()["fields"] if field["enabled"]]
        draft.column_mappings = {key: start + index for index, key in enumerate(keys)}
        return draft

    def test_title_tab_draws_its_rows_and_the_fields_placed_automatically(self):
        self.sheet.values = [["Spring registrations", "", "Owner"], [], ["Notes"]]
        canvas = self.canvas()
        self.assertEqual(canvas["title"], "Registrations")
        self.assertFalse(canvas["managed"])
        self.assertEqual((canvas["header_row"], canvas["next_row"], canvas["added"]), (1, 4, 1))
        self.assertEqual(canvas["rows"], [["Spring registrations", "", "Owner"], [], ["Notes"]])
        self.assertEqual((canvas["more_rows"], canvas["grid"]), (0, {"rows": 100, "columns": 26}))
        enabled = [field for field in canvas["fields"] if field["enabled"]]
        self.assertEqual([field["column"] for field in enabled], list(range(27, 27 + len(enabled))))
        self.assertEqual(canvas["columns"], 26 + len(enabled) + canvas_module.EXTRA_COLUMNS)
        self.assertFalse(any(field["locked"] for field in canvas["fields"]))
        self.assertEqual(
            {field["key"] for field in canvas["fields"] if field["required"]}, {"registration_id", "status"}
        )
        self.assertFalse(self.spreadsheet.batches)

    def test_fields_turned_off_have_no_column_until_bound(self):
        self.config.field_settings = {"phone": {"enabled": False}}
        fields = {field["key"]: field for field in self.canvas(self.config)["fields"]}
        self.assertEqual((fields["phone"]["enabled"], fields["phone"]["column"]), (False, None))

    def test_placed_table_maps_each_field_and_writes_below_the_tab_content(self):
        self.sheet.values = [["Spring registrations"], [], ["Notes", "Owner"], ["Badges", "Maria"]]
        draft = self.placed(header_row=6, start=2)
        preview = inspect_registration_sheet(self.event, config=draft)
        enabled = [field for field in preview["canvas"]["fields"] if field["enabled"]]
        self.assertEqual([field["column"] for field in enabled], list(range(2, 2 + len(enabled))))
        self.assertEqual((preview["canvas"]["header_row"], preview["canvas"]["next_row"]), (6, 7))
        self.assertEqual(preview["conflicts"], [])
        self.assertEqual(preview["layout"]["warnings"], [])
        self.assertIn("The table starts at B, where it was placed.", preview["layout"]["notes"])

    def test_a_column_taken_over_keeps_its_header_unless_the_label_was_changed(self):
        self.sheet.values = [["Spring registrations", "Owner"]]
        draft = self.placed(header_row=1, start=2)
        self.assertEqual(self.canvas(draft)["fields"][0]["label"], "Owner")
        draft.field_settings = {**draft.field_settings, "order": {"label": "No."}}
        self.assertEqual(self.canvas(draft)["fields"][0]["label"], "No.")

    def test_managed_tab_locks_the_bound_fields_and_keeps_turned_off_columns(self):
        sync_registrations_to_sheet(self.event)
        self.config.field_settings = {"organization": {"enabled": True}, "phone": {"enabled": False}}
        canvas = self.canvas(self.config)
        fields = {field["key"]: field for field in canvas["fields"]}
        self.assertTrue(canvas["managed"])
        self.assertTrue(fields["order"]["locked"])
        self.assertEqual((fields["phone"]["enabled"], fields["phone"]["locked"]), (False, True))
        self.assertEqual(fields["phone"]["column"], self.bindings()["phone"])
        self.assertEqual(canvas["next_row"], 3)
        self.assertEqual(canvas["conflicts"], [])

    def test_long_tabs_and_cells_are_cut(self):
        self.sheet.row_count = 200
        self.sheet.values = [[f"Row {row}", "x" * 80] for row in range(1, 61)]
        canvas = self.canvas()
        self.assertEqual((len(canvas["rows"]), canvas["more_rows"]), (canvas_module.ROWS, 60 - canvas_module.ROWS))
        self.assertEqual(len(canvas["rows"][0][1]), canvas_module.CELL_CHARS)
        self.assertTrue(canvas["rows"][0][1].endswith("…"))
        self.assertEqual(canvas["next_row"], 61)
