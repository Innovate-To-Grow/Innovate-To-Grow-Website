"""Column-binding conflicts read from worksheet metadata block the sync before anything is written."""

import json
import uuid

from apps.event.services.registration_sheet_sync import inspect_registration_sheet, sync_registrations_to_sheet
from apps.event.services.registration_sheet_sync.worksheet.sheets import RegistrationSyncConflict
from apps.event.services.registration_sheet_sync.worksheet.snapshot import LABEL_METADATA_PREFIX, METADATA_PREFIX
from apps.event.tests.services.registration_sheet.managed.test_managed_registration_sheet_sync import (
    _ManagedRegistrationSheetCase,
)

FOREIGN = "This worksheet is managed by a different event. Choose a separate worksheet."


class ManagedColumnMetadataConflictTests(_ManagedRegistrationSheetCase):
    def own_key(self):
        return f"{METADATA_PREFIX}{self.event.pk}"

    def add_metadata(self, key, value, location):
        self.sheet.metadata.append(
            {
                "metadataId": 900 + len(self.sheet.metadata),
                "metadataKey": key,
                "metadataValue": value,
                "location": location,
            }
        )

    def assertBlocked(self, message):
        preview = inspect_registration_sheet(self.event)
        self.assertIn(message, preview["conflicts"])
        self.assertFalse(preview["can_sync"])
        writes = len(self.sheet.spreadsheet.batches)
        with self.assertRaises(RegistrationSyncConflict):
            sync_registrations_to_sheet(self.event)
        self.assertEqual(len(self.sheet.spreadsheet.batches), writes)

    def test_invalid_label_metadata_is_a_conflict(self):
        sync_registrations_to_sheet(self.event)
        self.add_metadata(f"{LABEL_METADATA_PREFIX}{self.event.pk}", "{not json", {"sheetId": 42})
        self.assertBlocked("Invalid or duplicate configured-label metadata.")

    def test_duplicate_label_metadata_is_a_conflict(self):
        sync_registrations_to_sheet(self.event)
        value = json.dumps({"key": "first_name", "label": "Given"})
        self.add_metadata(f"{LABEL_METADATA_PREFIX}{self.event.pk}", value, {"sheetId": 42})
        self.add_metadata(f"{LABEL_METADATA_PREFIX}{self.event.pk}", value, {"sheetId": 42})
        self.assertBlocked("Invalid or duplicate configured-label metadata.")

    def test_other_events_label_or_column_metadata_marks_a_foreign_worksheet(self):
        for prefix in (LABEL_METADATA_PREFIX, METADATA_PREFIX):
            with self.subTest(prefix=prefix):
                self.sheet.metadata = []
                self.add_metadata(f"{prefix}{uuid.uuid4()}", "first_name", {"sheetId": 42})
                self.assertBlocked(FOREIGN)

    def test_metadata_of_other_sheets_or_apps_is_ignored(self):
        self.add_metadata(f"{METADATA_PREFIX}{uuid.uuid4()}", "first_name", {"sheetId": 7})
        self.add_metadata("someone.else:key", "x", {"sheetId": 42})
        self.assertEqual(inspect_registration_sheet(self.event)["conflicts"], [])

    def binding(self, key):
        return next(item for item in self.sheet.metadata if item["metadataValue"] == key)

    def test_column_binding_moved_onto_a_row_is_invalid(self):
        sync_registrations_to_sheet(self.event)
        self.binding("phone")["location"]["dimensionRange"].update(dimension="ROWS", startIndex=4, endIndex=5)
        self.assertBlocked("Invalid managed column location: phone.")

    def test_binding_spanning_several_columns_is_invalid(self):
        sync_registrations_to_sheet(self.event)
        self.binding("first_name")["location"]["dimensionRange"]["endIndex"] += 2
        self.assertBlocked("Duplicate or invalid managed column binding: first_name.")

    def test_two_fields_bound_to_one_column_are_invalid(self):
        sync_registrations_to_sheet(self.event)
        first = self.binding("first_name")["location"]["dimensionRange"]
        self.binding("last_name")["location"]["dimensionRange"].update(
            startIndex=first["startIndex"], endIndex=first["endIndex"]
        )
        preview = inspect_registration_sheet(self.event)
        self.assertTrue(
            any(error.startswith("Duplicate or invalid managed column binding") for error in preview["conflicts"])
        )

    def test_missing_header_marker_and_id_binding_are_reported(self):
        sync_registrations_to_sheet(self.event)
        self.sheet.metadata = [
            item for item in self.sheet.metadata if item["metadataValue"] not in {"__header__", "registration_id"}
        ]
        preview = inspect_registration_sheet(self.event)
        self.assertTrue(any("header row metadata is missing" in error for error in preview["conflicts"]))
        self.assertTrue(any("Registration ID column metadata is missing" in error for error in preview["conflicts"]))

    def test_changed_header_row_setting_on_a_managed_sheet_is_a_conflict(self):
        sync_registrations_to_sheet(self.event)
        self.config.header_row = 2
        self.config.save()
        self.assertBlocked(
            "Managed header row does not match the configured header row. Correct the setting before syncing."
        )
