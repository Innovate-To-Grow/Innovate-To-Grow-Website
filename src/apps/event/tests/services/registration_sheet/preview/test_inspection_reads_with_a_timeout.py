"""Every Google request an inspection makes (Check connection, Preview changes, the live preview) carries a timeout,
so a hung Google answer fails the preview instead of holding a server request slot. Real gspread over a recorded
session; sync runs keep gspread's default."""

import json
from types import SimpleNamespace
from unittest.mock import patch

import gspread
from django.test import TestCase
from requests import Response

from apps.event.services.registration_sheet_sync import _get_worksheet, inspect_registration_sheet
from apps.event.tests.helpers import make_event

_TAB = {
    "sheetId": 7,
    "title": "Fall 2026",
    "index": 0,
    "sheetType": "GRID",
    "gridProperties": {"rowCount": 1000, "columnCount": 30},
}


class _RecordedSheetsApi:
    """Answers the reads of an inspection for one tab whose only content is a title in A1, and records the timeout
    each request was sent with."""

    def __init__(self):
        self.timeouts = []

    def request(self, method, url, timeout=None, **_kwargs):
        self.timeouts.append(timeout)
        if "/values:batchGet" in url:
            body = {"spreadsheetId": "test-sheet", "valueRanges": []}
        elif "/values/" in url:
            body = {"range": "'Fall 2026'!A1:AD1000", "majorDimension": "ROWS", "values": [["Fall 2026"]]}
        else:
            body = {
                "spreadsheetId": "test-sheet",
                "properties": {"title": "Registrations"},
                "sheets": [{"properties": _TAB}],
            }
        response = Response()
        response.status_code = 200
        response._content = json.dumps(body).encode()
        return response


class InspectionTimeoutTests(TestCase):
    def setUp(self):
        self.event = make_event(registration_sheet_id="test-sheet", registration_sheet_gid=7)
        self.api = _RecordedSheetsApi()
        credentials = SimpleNamespace(
            is_configured=True, get_credentials_info=lambda: {"client_email": "x@example.com"}
        )
        for target, value in (
            ("apps.event.services.registration_sheet_sync.GoogleCredentialConfig.load", credentials),
            ("gspread.service_account_from_dict", gspread.Client(auth=None, session=self.api)),
        ):
            mock = patch(target, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)

    def test_every_read_of_an_inspection_has_a_timeout(self):
        preview = inspect_registration_sheet(self.event, include_tabs=True)
        self.assertEqual(preview["connection"]["worksheet_title"], "Fall 2026")
        self.assertEqual(preview["worksheets"]["error"], "")
        # Opening the spreadsheet, finding the tab, its values and metadata, then the tab list and its header rows.
        self.assertEqual(self.api.timeouts, [(5, 20)] * 6)

    def test_without_a_timeout_gspread_waits_as_before(self):
        _get_worksheet(self.event)
        self.assertEqual(self.api.timeouts, [None, None])
