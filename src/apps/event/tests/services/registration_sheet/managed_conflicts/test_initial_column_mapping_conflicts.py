"""First-setup column adoption: a mapping onto a taken column is a conflict, not a guess; one past the grid adds
columns up to it."""

from copy import deepcopy

from apps.event.services.registration_sheet_sync import inspect_registration_sheet, sync_registrations_to_sheet
from apps.event.services.registration_sheet_sync.worksheet.sheets import RegistrationSyncError
from apps.event.tests.services.registration_sheet.managed.test_managed_registration_sheet_sync import (
    _ManagedRegistrationSheetCase,
)


class InitialColumnMappingConflictTests(_ManagedRegistrationSheetCase):
    def setUp(self):
        super().setUp()
        self.sheet.values = [["Registration ID", "First Name", "Surname"], [str(self.registration.pk), "Ada", "L"]]

    def conflicts(self, mappings):
        draft = deepcopy(self.config)
        draft.column_mappings = mappings
        return inspect_registration_sheet(self.event, config=draft)["conflicts"]

    def test_mapping_beyond_the_worksheet_grid_grows_the_grid(self):
        self.assertEqual(self.conflicts({"first_name": 26}), [])
        self.assertEqual(self.conflicts({"first_name": 30}), [])
        self.config.column_mappings = {"first_name": 30}
        self.config.save()
        sync_registrations_to_sheet(self.event)
        self.assertEqual(self.column("first_name"), 30)
        self.assertEqual(self.sheet.values[0][29], "First Name")

    def test_mapping_rejected_by_config_validation_never_reaches_the_planner(self):
        for mappings in ({"first_name": 0}, {"first_name": True}, {"first_name": 2, "last_name": 2}):
            with self.subTest(mappings=mappings), self.assertRaisesMessage(RegistrationSyncError, "column_mappings"):
                self.conflicts(mappings)
        self.assertFalse(self.sheet.spreadsheet.batches)

    def test_in_range_mapping_adopts_that_column(self):
        self.assertEqual(self.conflicts({"last_name": 3}), [])
        self.config.column_mappings = {"last_name": 3}
        self.config.save()
        sync_registrations_to_sheet(self.event)
        self.assertEqual(self.column("last_name"), 3)
        self.assertEqual(self.sheet.values[0][2], "Surname")

    def test_mapping_onto_the_adopted_id_column_collides(self):
        conflicts = self.conflicts({"first_name": 1})
        self.assertIn("Column 1 is assigned to more than one managed field.", conflicts)
