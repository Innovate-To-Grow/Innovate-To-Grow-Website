"""T2: real gspread parsing. Google leaves ``values`` out of ``values.get`` for a tab that holds nothing, and gspread
6.2.1 returns ``[[]]`` for it; the snapshot reads that as an empty tab, whichever shape a gspread release returns."""

import json

from django.test import SimpleTestCase
from gspread.http_client import HTTPClient
from gspread.spreadsheet import Spreadsheet
from requests import Response

from apps.event.services.registration_sheet_sync.worksheet.snapshot import read_snapshot

_TAB = {
    "sheetId": 7,
    "title": "Fall 2026",
    "index": 0,
    "sheetType": "GRID",
    "gridProperties": {"rowCount": 1000, "columnCount": 30},
}


class _SheetsApi:
    """Answers the two reads a snapshot makes (``values.get`` and ``spreadsheets.get``) for one 30-column tab."""

    def __init__(self, values=None):
        self.values = values  # None: no "values" key, as Google answers for a tab with no values.

    def request(self, method, url, **_kwargs):
        if "/values/" in url:
            body = {"range": "'Fall 2026'!A1:AD1000", "majorDimension": "ROWS"}
            if self.values is not None:
                body["values"] = self.values
        else:
            body = {
                "spreadsheetId": "spreadsheet",
                "properties": {"title": "Registrations"},
                "sheets": [{"properties": _TAB}],
            }
        response = Response()
        response.status_code = 200
        response._content = json.dumps(body).encode()
        return response


def _snapshot(values=None):
    spreadsheet = Spreadsheet(HTTPClient(auth=None, session=_SheetsApi(values)), {"id": "spreadsheet"})
    return read_snapshot(spreadsheet.get_worksheet_by_id(_TAB["sheetId"]))


class GspreadEmptyTabTests(SimpleTestCase):
    def test_tab_with_no_values_reads_as_empty(self):
        snapshot = _snapshot()
        self.assertEqual(snapshot.values, [])
        self.assertFalse(snapshot.has_content)
        self.assertEqual(snapshot.column_count, 30)

    def test_whitespace_cells_are_kept_but_are_not_content(self):
        snapshot = _snapshot([[" "], [], ["", "\t"]])
        self.assertEqual(snapshot.values, [[" "], [], ["", "\t"]])
        self.assertFalse(snapshot.has_content)

    def test_values_are_read_unchanged(self):
        snapshot = _snapshot([["", "Order"], [], ["", "1"]])
        self.assertEqual(snapshot.values, [["", "Order"], [], ["", "1"]])
        self.assertTrue(snapshot.has_content)
