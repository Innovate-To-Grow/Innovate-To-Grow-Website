"""Shared setup for the placement tests: absolute column positions, not positions relative to the metadata."""

from apps.event.services.registration_sheet_sync.plan.schema import registration_fields
from apps.event.services.registration_sheet_sync.worksheet.snapshot import METADATA_PREFIX
from apps.event.tests.services.registration_sheet.managed.test_managed_registration_sheet_sync import (
    _ManagedRegistrationSheetCase,
)


class PlacementCase(_ManagedRegistrationSheetCase):
    """An event with the 13 managed columns Fall 2026 has: phone, secondary email and Organization on."""

    def setUp(self):
        super().setUp()
        self.config.field_settings = {"organization": {"enabled": True}}
        self.config.save()

    def columns_from_a(self):
        """Every enabled field in schema order from column A: Order is 1 and Registration ID is 13."""
        keys = [field.key for field in registration_fields(self.event, self.config) if field.enabled]
        return {key: index + 1 for index, key in enumerate(keys)}

    def bindings(self, sheet=None):
        """Field key -> 1-based column, as the worksheet's column developer metadata records it."""
        return {
            entry["metadataValue"]: entry["location"]["dimensionRange"]["startIndex"] + 1
            for entry in (sheet or self.sheet).metadata
            if entry["metadataKey"] == f"{METADATA_PREFIX}{self.event.pk}"
            and entry["location"]["dimensionRange"]["dimension"] == "COLUMNS"
        }

    def requests(self, name, batch=-1):
        """The payloads of every ``name`` request in one batch, the last by default."""
        return [request[name] for request in self.sheet.spreadsheet.batches[batch]["requests"] if name in request]


def delete_leading_columns(sheet, count):
    """Delete whole columns A onward the way Google does: cells shift left, and column metadata, protections and
    hidden flags move with their columns. The deleted columns must hold none of those."""
    sheet.values = [row[count:] for row in sheet.values]
    sheet.col_count -= count
    for entry in sheet.metadata:
        span = entry["location"]["dimensionRange"]
        if span["dimension"] == "COLUMNS":
            span["startIndex"] -= count
            span["endIndex"] -= count
    for protection in sheet.protections:
        protection["range"]["startColumnIndex"] -= count
        protection["range"]["endColumnIndex"] -= count
    sheet.hidden = {column - count for column in sheet.hidden}
