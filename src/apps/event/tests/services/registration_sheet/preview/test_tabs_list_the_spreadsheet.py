"""The preview lists every tab of the spreadsheet: its name, grid size, whether it is the selected one, whether a
registration sync manages it, and its header labels. Two reads, and only when asked for; never a write."""

import uuid
from copy import deepcopy
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.event.services.registration_sheet_sync import inspect_registration_sheet, sync_registrations_to_sheet
from apps.event.services.registration_sheet_sync.preview import tabs as tab_listing
from apps.event.services.registration_sheet_sync.worksheet.snapshot import METADATA_PREFIX
from apps.event.tests.services.registration_sheet.managed.sheet_fakes import api_error

from .preview_case import PreviewCase

BACKUP = "Registrations backup 20261215-101010-123456"


class SpreadsheetTabsTests(PreviewCase):
    def setUp(self):
        super().setUp()
        spring = self.tab("Spring 2026", [["Order", "First Name", "Last Name", "Phone", "When Started", "Ticket Code"]])
        spring.metadata.append(
            {
                "metadataId": 900,
                "metadataKey": f"{METADATA_PREFIX}{uuid.uuid4()}",
                "metadataValue": "registration_id",
                "location": {
                    "dimensionRange": {"sheetId": spring.id, "dimension": "COLUMNS", "startIndex": 5, "endIndex": 6}
                },
                "visibility": "DOCUMENT",
            }
        )
        self.tab(BACKUP, cols=13)
        self.tab("Bob's notes", [["Name", "", "Email"]], rows=2, cols=3)

    def listing(self, **options):
        self.spreadsheet.reads.clear()
        return inspect_registration_sheet(self.event, include_tabs=True, **options)["worksheets"]

    def test_every_tab_is_listed_with_its_size_owner_and_header(self):
        sync_registrations_to_sheet(self.event)
        listing = self.listing()
        self.assertEqual((listing["header_row"], listing["error"]), (1, ""))
        summary = [
            (tab["gid"], tab["title"], tab["rows"], tab["columns"], tab["last_letter"], tab["selected"])
            for tab in listing["tabs"]
        ]
        self.assertEqual(
            summary,
            [
                (42, "Registrations", 100, 26, "Z", True),
                (43, "Spring 2026", 100, 26, "Z", False),
                (44, BACKUP, 100, 13, "M", False),
                (45, "Bob's notes", 2, 3, "C", False),
            ],
        )
        owners = [(tab["managed_by"], tab["backup"], tab["is_grid"], tab["hidden"]) for tab in listing["tabs"]]
        self.assertEqual(
            owners,
            [
                ("this event", False, True, False),
                ("another event", False, True, False),
                ("", True, True, False),
                ("", False, True, False),
            ],
        )
        headers = [(tab["header"], tab["more_labels"], tab["header_read"]) for tab in listing["tabs"]]
        self.assertEqual(
            headers,
            [
                (["Order", "First Name", "Last Name", "Phone"], 9, True),
                (["Order", "First Name", "Last Name", "Phone"], 2, True),
                ([], 0, True),
                (["Name", "Email"], 0, True),
            ],
        )

    def test_two_reads_and_no_writes(self):
        batches = len(self.spreadsheet.batches)
        self.listing()
        self.assertEqual([kind for kind, _ in self.spreadsheet.reads], ["metadata", "metadata", "values"])
        self.assertEqual(
            self.spreadsheet.reads[2][1],
            ["'Registrations'!1:1", "'Spring 2026'!1:1", f"'{BACKUP}'!1:1", "'Bob''s notes'!1:1"],
        )
        self.assertEqual(len(self.spreadsheet.batches), batches)

    def test_tabs_are_read_only_when_asked_for(self):
        self.spreadsheet.reads.clear()
        preview = inspect_registration_sheet(self.event)
        self.assertIsNone(preview["worksheets"])
        self.assertEqual([kind for kind, _ in self.spreadsheet.reads], ["metadata"])

    def test_tabs_shorter_than_the_header_row_are_not_read(self):
        draft = deepcopy(self.config)
        draft.header_row = 3
        listing = self.listing(config=draft)
        self.assertEqual(listing["header_row"], 3)
        self.assertEqual([tab["header_read"] for tab in listing["tabs"]], [True, True, True, False])
        self.assertNotIn("'Bob''s notes'!3:3", self.spreadsheet.reads[-1][1])

    def test_no_header_read_when_no_tab_reaches_the_header_row(self):
        draft = deepcopy(self.config)
        draft.header_row = 101
        listing = self.listing(config=draft)
        self.assertEqual([kind for kind, _ in self.spreadsheet.reads], ["metadata", "metadata"])
        self.assertFalse(any(tab["header_read"] for tab in listing["tabs"]))

    def test_header_rows_are_read_for_the_first_30_tabs_only(self):
        for number in range(30):
            self.tab(f"Extra {number}")
        listing = self.listing()
        self.assertEqual(len(listing["tabs"]), 34)
        self.assertEqual(len(self.spreadsheet.reads[-1][1]), 30)
        self.assertEqual(sum(tab["header_read"] for tab in listing["tabs"]), 30)

    def test_a_refused_header_read_still_lists_the_tabs(self):
        with patch.object(self.spreadsheet, "values_batch_get", side_effect=api_error("Quota exceeded", 429)):
            preview = inspect_registration_sheet(self.event, include_tabs=True)
        listing = preview["worksheets"]
        self.assertEqual(len(listing["tabs"]), 4)
        self.assertFalse(any(tab["header_read"] for tab in listing["tabs"]))
        self.assertEqual(listing["error"], "Unable to read the tabs' header rows: APIError: [429]: Quota exceeded")
        self.assertEqual(preview["layout"]["first_column"], "A")

    def test_a_refused_tab_listing_leaves_the_rest_of_the_preview(self):
        fetch = self.spreadsheet.fetch_sheet_metadata

        def refuse_tab_listing(params=None):
            if "rowMetadata" not in (params or {}).get("fields", ""):
                raise api_error("Quota exceeded", 429)
            return fetch(params)

        with patch.object(self.spreadsheet, "fetch_sheet_metadata", side_effect=refuse_tab_listing):
            preview = inspect_registration_sheet(self.event, include_tabs=True)
        self.assertEqual(preview["worksheets"]["tabs"], [])
        self.assertTrue(
            preview["worksheets"]["error"].startswith("Unable to list the spreadsheet's tabs: APIError: [429]")
        )
        self.assertTrue(preview["can_sync"])


class TabPropertiesTests(SimpleTestCase):
    def test_chart_and_hidden_tabs(self):
        chart = tab_listing._tab({"properties": {"sheetId": 9, "title": "Chart", "sheetType": "OBJECT"}}, 42, "event")
        self.assertEqual(
            (chart["is_grid"], chart["rows"], chart["columns"], chart["last_letter"], chart["selected"]),
            (False, 0, 0, "", False),
        )
        hidden = tab_listing._tab(
            {
                "properties": {
                    "sheetId": 42,
                    "title": "Old",
                    "hidden": True,
                    "gridProperties": {"rowCount": 5, "columnCount": 30},
                }
            },
            42,
            "event",
        )
        self.assertEqual((hidden["hidden"], hidden["selected"], hidden["last_letter"]), (True, True, "AD"))

    def test_range_quotes_the_title(self):
        self.assertEqual(tab_listing._range("Bob's tab", 2), "'Bob''s tab'!2:2")
