"""Shared setup for the preview tests: the placement event, its tab in a spreadsheet that can also list its tabs."""

import re
from unittest.mock import patch

from apps.event.tests.services.registration_sheet.managed.sheet_fakes import FakeSpreadsheet, FakeWorksheet
from apps.event.tests.services.registration_sheet.placement.placement_case import PlacementCase

_HEADER_RANGE = re.compile(r"^'(?P<title>(?:[^']|'')*)'!(?P<row>\d+):(?P=row)$")


class TabsFakeSpreadsheet(FakeSpreadsheet):
    """Also answers ``values_batch_get`` as Google does (one value range per range asked for, without ``values`` when
    the row is empty) and records every read."""

    def __init__(self):
        super().__init__()
        self.reads = []

    def fetch_sheet_metadata(self, params=None):
        self.reads.append(("metadata", (params or {}).get("fields", "")))
        return super().fetch_sheet_metadata(params)

    def values_batch_get(self, ranges, params=None):
        self.reads.append(("values", list(ranges)))
        sheets = {sheet.title: sheet for sheet in self.sheets.values()}
        found = []
        for name in ranges:
            match = _HEADER_RANGE.match(name)
            values = sheets[match["title"].replace("''", "'")].get_all_values()
            row = int(match["row"])
            cells = values[row - 1] if row <= len(values) else []
            found.append({"range": name, "majorDimension": "ROWS", **({"values": [cells]} if cells else {})})
        return {"spreadsheetId": "test-sheet", "valueRanges": found}


class PreviewCase(PlacementCase):
    """The placement event (13 managed fields) with its tab, gid 42 "Registrations", in a ``TabsFakeSpreadsheet``."""

    def setUp(self):
        super().setUp()
        self.spreadsheet = TabsFakeSpreadsheet()
        self.sheet = FakeWorksheet(spreadsheet=self.spreadsheet)
        mock = patch("apps.event.services.registration_sheet_sync._get_worksheet", return_value=self.sheet)
        mock.start()
        self.addCleanup(mock.stop)

    def tab(self, title, values=None, **options):
        """Another tab in the same spreadsheet."""
        return FakeWorksheet(
            values, sheet_id=max(self.spreadsheet.sheets) + 1, title=title, spreadsheet=self.spreadsheet, **options
        )


def kinds(layout):
    """Each column the map draws as (letters, kind); a run of blank columns is one span such as "N–AD"."""
    return [(segment["letter"], segment["kind"]) for segment in layout["segments"]]
