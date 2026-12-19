"""Moving a synced table: the block, its metadata, the hidden protected ID column and the header row setting move
together after a backup; a move that would leave content beside the table, or cover other content, is refused."""

from apps.event.services.registration_sheet_sync import (
    RegistrationSyncError,
    inspect_registration_sheet,
    move_registration_table,
    review_table_move,
)

from .move_case import MoveCase


class MoveSyncedTableTests(MoveCase):
    def move(self, row, column):
        review = review_table_move(self.event, to_row=row, to_column=column)
        self.assertEqual(review["blockers"], [])
        return move_registration_table(
            self.event, to_row=row, to_column=column, expected_fingerprint=review["fingerprint"]
        )

    def test_the_table_moves_with_its_metadata_and_the_sync_follows_it(self):
        self.sync()
        before = self.bindings()
        self.assertEqual((before["order"], before["registration_id"], self.header_marker_row()), (1, 13, 1))
        review = review_table_move(self.event, to_row=5, to_column=3)
        self.assertEqual((review["source"], review["target"]), ("A1:M2", "C5:O6"))

        self.assertEqual(self.move(5, 3), "C5:O6")

        self.assertEqual(self.bindings(), {key: column + 2 for key, column in before.items()})
        self.assertEqual(self.header_marker_row(), 5)
        self.assertEqual((self.cell(5, 3), self.cell(6, 4), self.cell(1, 1), self.cell(2, 2)), ("Order", "Ada", "", ""))
        self.assertEqual(self.sheet.hidden, {15})
        self.assertEqual(
            [(item["range"]["startColumnIndex"], item["range"]["endColumnIndex"]) for item in self.sheet.protections],
            [(14, 15)],
        )
        self.assertEqual(len(self.sheet.spreadsheet.backups), 1)
        self.config.refresh_from_db()
        self.assertEqual((self.config.header_row, self.config.column_mappings), (5, {}))

        self.add_registration()
        preview = inspect_registration_sheet(self.event)
        self.assertEqual(
            (preview["conflicts"], preview["counts"]["added"], preview["counts"]["header_changes"]), ([], 1, 0)
        )
        metadata = len(self.sheet.metadata)
        self.sync()
        self.assertEqual((self.cell(7, 4), len(self.sheet.metadata)), ("Grace", metadata))

    def test_a_table_moves_up_to_a_spot_below_other_content(self):
        self.sheet.values = [["Fall 2026"], [], []]
        self.config.header_row = 4
        self.config.column_mappings = self.columns_from_a()
        self.config.save()
        self.sync()
        self.assertEqual(self.header_marker_row(), 4)
        blocked = review_table_move(self.event, to_row=1, to_column=1)["blockers"]
        self.assertEqual(len(blocked), 1)
        self.assertIn("A1 hold content where the table would go", blocked[0])
        beside = review_table_move(self.event, to_row=1, to_column=2)
        self.assertEqual((beside["blockers"], beside["warnings"]), ([], ["A1 will sit beside the moved table's rows."]))
        self.assertEqual(self.move(2, 1), "A2:M3")
        self.assertEqual(
            (self.cell(1, 1), self.cell(2, 1), self.cell(3, 2), self.cell(4, 1)), ("Fall 2026", "Order", "Ada", "")
        )

    def test_content_beside_the_table_stays_behind_with_a_warning(self):
        self.sync()
        self.sheet.values[0].append("Checked in?")
        self.sheet.values[1].append("yes")
        canvas = inspect_registration_sheet(self.event)["canvas"]
        self.assertEqual(canvas["table"]["blocked"], "")
        self.assertIn("N1, N2 beside the table's rows stay where they are", canvas["table"]["beside"])
        review = review_table_move(self.event, to_row=5, to_column=1)
        self.assertEqual((review["blockers"], review["warnings"]), ([], [canvas["table"]["beside"]]))

        self.assertEqual(self.move(5, 1), "A5:M6")

        self.assertEqual(
            (self.cell(1, 14), self.cell(2, 14), self.cell(1, 1), self.cell(5, 1)), ("Checked in?", "yes", "", "Order")
        )
        self.assertEqual(inspect_registration_sheet(self.event)["conflicts"], [])

    def test_a_move_never_pastes_over_content(self):
        self.sync()
        self.sheet.values[0].append("Checked in?")
        batches = len(self.sheet.spreadsheet.batches)
        review = review_table_move(self.event, to_row=1, to_column=2)
        self.assertEqual(len(review["blockers"]), 1)
        self.assertIn("N1 hold content where the table would go", review["blockers"][0])
        with self.assertRaisesMessage(RegistrationSyncError, "where the table would go"):
            move_registration_table(self.event, to_row=1, to_column=2, expected_fingerprint=review["fingerprint"])
        self.assertEqual((len(self.sheet.spreadsheet.batches), self.sheet.spreadsheet.backups), (batches, []))

    def test_a_move_needs_the_reviewed_worksheet(self):
        self.sync()
        review = review_table_move(self.event, to_row=3, to_column=1)
        self.sheet.values.append(["", "Late edit"])
        with self.assertRaisesMessage(RegistrationSyncError, "changed since the review"):
            move_registration_table(self.event, to_row=3, to_column=1, expected_fingerprint=review["fingerprint"])
        self.assertEqual((self.header_marker_row(), self.sheet.spreadsheet.backups), (1, []))

    def test_the_same_place_and_places_off_the_sheet_are_refused(self):
        self.sync()
        self.assertIn("already starts at A1", review_table_move(self.event, to_row=1, to_column=1)["blockers"][0])
        self.assertIn("can't start at row 1001", review_table_move(self.event, to_row=1001, to_column=1)["blockers"][0])

    def test_a_tab_never_synced_has_no_table_to_move(self):
        with self.assertRaisesMessage(RegistrationSyncError, "no synced table to move"):
            review_table_move(self.event, to_row=3, to_column=1)
        self.assertIsNone(inspect_registration_sheet(self.event)["canvas"]["table"])

    def test_the_canvas_gives_the_editor_the_synced_block(self):
        self.sync()
        table = inspect_registration_sheet(self.event)["canvas"]["table"]
        self.assertEqual(table, {"last_row": 2, "first_column": 1, "last_column": 13, "blocked": "", "beside": ""})
