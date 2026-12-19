"""Reordering a synced table's columns: whole columns move, each row stays together, and the next sync follows every
field to its new column; columns of fields turned off keep their place."""

from apps.event.services.registration_sheet_sync import (
    RegistrationSyncError,
    inspect_registration_sheet,
    reorder_registration_columns,
    review_column_order,
)

from .move_case import MoveCase


class ReorderSyncedColumnsTests(MoveCase):
    def order(self):
        return sorted(self.bindings(), key=self.bindings().get)

    def reorder(self, order):
        review = review_column_order(self.event, order=order)
        self.assertEqual(review["blockers"], [])
        return reorder_registration_columns(self.event, order=order, expected_fingerprint=review["fingerprint"])

    def test_columns_trade_places_and_the_sync_follows_them(self):
        self.sync()
        before = self.bindings()
        order = self.order()
        order.insert(0, order.pop(order.index("last_name")))  # Last Name first

        self.assertIn("A Last Name", self.reorder(order))

        after = self.bindings()
        self.assertEqual(sorted(after, key=after.get), order)
        self.assertEqual(sorted(after.values()), sorted(before.values()))
        self.assertEqual(
            (self.cell(1, 1), self.cell(2, 1), self.cell(1, 2), self.cell(2, 3)),
            ("Last Name", "Lovelace", "Order", "Ada"),
        )
        self.assertEqual(self.sheet.hidden, {after["registration_id"]})
        self.assertEqual(self.sheet.protections[0]["range"]["startColumnIndex"], after["registration_id"] - 1)
        self.assertEqual(len(self.sheet.spreadsheet.backups), 1)
        self.add_registration()
        preview = inspect_registration_sheet(self.event)
        self.assertEqual(
            (preview["conflicts"], preview["counts"]["added"], preview["counts"]["header_changes"]), ([], 1, 0)
        )
        self.sync()
        self.assertEqual((self.cell(3, 1), self.cell(3, 3)), ("Hopper", "Grace"))

    def test_a_turned_off_column_keeps_its_place(self):
        self.sync()
        self.config.field_settings = {"organization": {"enabled": True}, "phone": {"enabled": False}}
        self.config.save()
        phone = self.bindings()["phone"]
        order = [key for key in self.order() if key != "phone"]
        order.reverse()
        self.reorder(order)
        after = self.bindings()
        self.assertEqual(after["phone"], phone)
        self.assertEqual([key for key in sorted(after, key=after.get) if key != "phone"], order)

    def test_content_above_the_table_moves_with_its_column_after_a_warning(self):
        self.sheet.values = [["Note on A", "", "Note on C"], []]
        self.config.header_row = 3
        self.config.column_mappings = self.columns_from_a()
        self.config.save()
        self.sync()
        order = self.order()
        order[0], order[1] = order[1], order[0]  # First Name before Order
        review = review_column_order(self.event, order=order)
        self.assertEqual(
            review["warnings"], ["A1 above the table move with their columns, since whole columns are moved."]
        )
        self.reorder(order)
        self.assertEqual((self.cell(1, 2), self.cell(1, 3), self.cell(3, 1)), ("Note on A", "Note on C", "First Name"))

    def test_an_order_that_changes_nothing_or_misses_a_column_is_refused(self):
        self.sync()
        self.assertIn("already in this order", review_column_order(self.event, order=self.order())["blockers"][0])
        self.assertIn("each once", review_column_order(self.event, order=self.order()[1:])["blockers"][0])
        review = review_column_order(self.event, order=self.order()[::-1])
        self.sheet.values[1][1] = "Changed"
        with self.assertRaisesMessage(RegistrationSyncError, "changed since the review"):
            reorder_registration_columns(
                self.event, order=self.order()[::-1], expected_fingerprint=review["fingerprint"]
            )
        self.assertEqual(self.sheet.spreadsheet.backups, [])

    def test_a_tab_never_synced_has_no_columns_to_reorder(self):
        with self.assertRaisesMessage(RegistrationSyncError, "no synced table"):
            review_column_order(self.event, order=["order"])
