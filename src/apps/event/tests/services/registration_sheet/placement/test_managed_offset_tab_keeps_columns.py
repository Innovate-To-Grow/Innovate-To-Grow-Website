"""T7, T9, T10: tabs with content. The fix changes only where a tab with no content starts; it never moves live
data, so a tab already bound at AE-AQ (the Fall 2026 layout) stays there until an operator moves it."""

from copy import deepcopy

from apps.event.services.registration_sheet_sync import inspect_registration_sheet, sync_registrations_to_sheet

from .placement_case import PlacementCase, delete_leading_columns


class ManagedOffsetTabTests(PlacementCase):
    def bind_at_ae(self):
        """A title in row 1 is content, so the first sync starts after the 30-column grid; clearing the title leaves
        the managed block at AE-AQ with A:AD empty, the layout the bug produced."""
        self.sheet.col_count = 30
        self.sheet.values = [["Fall 2026 registrations"]]
        sync_registrations_to_sheet(self.event)
        self.sheet.values[0][0] = ""
        return self.bindings()

    def test_title_in_row_1_still_starts_after_the_grid(self):
        # Pinned until the open product decision (step 2b) on a title-only row 1 changes it deliberately.
        bindings = self.bind_at_ae()
        self.assertEqual(bindings, {key: column + 30 for key, column in self.columns_from_a().items()})
        self.assertEqual(self.sheet.col_count, 43)

    def test_already_managed_offset_tab_is_never_moved(self):
        before = self.bind_at_ae()
        metadata = deepcopy(self.sheet.metadata)
        self.registration.attendee_first_name = "Grace"
        self.registration.save(update_fields=["attendee_first_name", "updated_at"])
        preview = inspect_registration_sheet(self.event)
        self.assertEqual({column["action"] for column in preview["columns"]}, {"keep"})
        self.assertEqual([column["column"] for column in preview["columns"]], list(range(31, 44)))
        self.assertEqual((preview["counts"]["added"], preview["counts"]["updated"]), (0, 1))
        self.assertEqual(preview["counts"]["header_changes"], 0)
        sync_registrations_to_sheet(self.event)
        self.assertEqual(self.bindings(), before)
        self.assertEqual(self.sheet.metadata, metadata)
        self.assertFalse(self.requests("createDeveloperMetadata") or self.requests("appendDimension"))
        self.assertEqual(self.sheet.col_count, 43)
        self.assertEqual(self.sheet.values[1][before["first_name"] - 1], "Grace")
        self.assertEqual((len(self.sheet.values), self.sheet.values[1][:30]), (2, [""] * 30))

    def test_deleting_the_blank_columns_moves_the_managed_block_to_a(self):
        self.bind_at_ae()
        delete_leading_columns(self.sheet, 30)
        preview = inspect_registration_sheet(self.event)
        self.assertEqual(
            [(column["column"], column["action"]) for column in preview["columns"]],
            [(column, "keep") for column in range(1, 14)],
        )
        self.assertEqual((preview["counts"]["added"], preview["counts"]["header_changes"]), (0, 0))
        self.assertEqual((preview["conflicts"], preview["can_sync"]), ([], True))
        sync_registrations_to_sheet(self.event)
        self.assertEqual(self.bindings(), self.columns_from_a())
        self.assertFalse(self.requests("createDeveloperMetadata") or self.requests("updateCells"))
        self.assertEqual((len(self.sheet.values), self.sheet.hidden), (2, {13}))
