"""Shared setup for moving a synced table: a spreadsheet that also cuts and pastes, and shows or hides columns, the
way Google does for the requests a move or a reorder sends (services/registration_sheet_sync/move/requests.py)."""

from unittest.mock import patch

from apps.event.services.registration_sheet_sync import sync_registrations_to_sheet
from apps.event.services.registration_sheet_sync.worksheet.snapshot import HEADER_MARKER, METADATA_PREFIX
from apps.event.tests.helpers import make_member, make_registration
from apps.event.tests.services.registration_sheet.managed.sheet_fakes import FakeSpreadsheet, FakeWorksheet
from apps.event.tests.services.registration_sheet.placement.placement_case import PlacementCase


class MovingSpreadsheet(FakeSpreadsheet):
    def _cutPaste(self, data, _index):
        source, destination = data["source"], data["destination"]
        sheet = self.sheets[source["sheetId"]]
        rows = range(source["startRowIndex"], source["endRowIndex"])
        columns = range(source["startColumnIndex"], source["endColumnIndex"])
        block = [[self._value(sheet, row, column) for column in columns] for row in rows]
        for row in rows:
            for column in columns:
                self._put(sheet, row, column, "")
        for row_offset, values in enumerate(block):
            for column_offset, value in enumerate(values):
                self._put(
                    sheet, destination["rowIndex"] + row_offset, destination["columnIndex"] + column_offset, value
                )

    @staticmethod
    def _value(sheet, row, column):
        return sheet.values[row][column] if row < len(sheet.values) and column < len(sheet.values[row]) else ""

    @staticmethod
    def _put(sheet, row, column, value):
        if row >= sheet.row_count or column >= sheet.col_count:
            raise AssertionError("A paste past the grid: grow it first.")
        while len(sheet.values) <= row:
            sheet.values.append([])
        while len(sheet.values[row]) <= column:
            sheet.values[row].append("")
        sheet.values[row][column] = value

    def _moveDimension(self, data, _index):
        """Whole columns move as Google moves them: cells, column metadata, protections and hidden flags."""
        source = data["source"]
        assert source["dimension"] == "COLUMNS" and source["endIndex"] == source["startIndex"] + 1
        sheet = self.sheets[source["sheetId"]]
        start, destination = source["startIndex"], data["destinationIndex"]
        order = list(range(sheet.col_count))
        order.insert(destination if destination < start else destination - 1, order.pop(start))
        new_index = {old: new for new, old in enumerate(order)}
        for row in sheet.values:
            row.extend([""] * (sheet.col_count - len(row)))
            row[:] = [row[old] for old in order]
        for entry in sheet.metadata:
            span = entry["location"]["dimensionRange"]
            if span["dimension"] == "COLUMNS":
                span["startIndex"] = new_index[span["startIndex"]]
                span["endIndex"] = span["startIndex"] + 1
        for protection in sheet.protections:
            grid = protection["range"]
            grid["startColumnIndex"] = new_index[grid["startColumnIndex"]]
            grid["endColumnIndex"] = grid["startColumnIndex"] + 1
        sheet.hidden = {new_index[column - 1] + 1 for column in sheet.hidden}

    def _updateDimensionProperties(self, data, _index):
        grid = data["range"]
        column = grid["startIndex"] + 1
        sheet = self.sheets[grid["sheetId"]]
        if data["properties"]["hiddenByUser"]:
            sheet.hidden.add(column)
        else:
            sheet.hidden.discard(column)


class MoveCase(PlacementCase):
    """The placement event (13 fields), synced once into an empty tab, so its table sits at A1:M2."""

    def setUp(self):
        super().setUp()
        self.sheet = FakeWorksheet(spreadsheet=MovingSpreadsheet())
        mock = patch("apps.event.services.registration_sheet_sync._get_worksheet", return_value=self.sheet)
        mock.start()
        self.addCleanup(mock.stop)

    def sync(self):
        sync_registrations_to_sheet(self.event)
        self.config.refresh_from_db()

    def add_registration(self, first_name="Grace"):
        member = make_member(email=f"{first_name.lower()}@example.com", first_name=first_name, last_name="Hopper")
        return make_registration(member, self.event, self.ticket, attendee_first_name=first_name)

    def header_marker_row(self):
        return next(
            entry["location"]["dimensionRange"]["startIndex"] + 1
            for entry in self.sheet.metadata
            if entry["metadataKey"] == f"{METADATA_PREFIX}{self.event.pk}" and entry["metadataValue"] == HEADER_MARKER
        )

    def cell(self, a1_row, column):
        values = self.sheet.values
        return values[a1_row - 1][column - 1] if a1_row <= len(values) and column <= len(values[a1_row - 1]) else ""
