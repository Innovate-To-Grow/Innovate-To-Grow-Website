"""Fixtures for the Google Sheet sync tools: a full-access connection with the sheet-sync opt-in, and a fake gspread
client serving in-memory worksheets, so no test reaches Google."""

from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

from django.core.cache import cache
from django.test import override_settings

from apps.mcp_server.models import McpCallLog
from apps.mcp_server.tests.admin_tools.support import AdminToolTestCase

SHEET_ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789secretSheet"
CREDENTIAL_PATHS = (
    "apps.event.services.schedule_sync.sheets.GoogleCredentialConfig",
    "apps.projects.services.sheet_sync.sheets.GoogleCredentialConfig",
)


class FakeWorksheet:
    def __init__(self, gid, title, records):
        self.id, self.title, self.records = gid, title, records

    def get_all_records(self):
        return [dict(record) for record in self.records]


class FakeSheets:
    """``gspread.service_account_from_dict`` stand-in: ``tabs`` maps a gid or title to a list of records."""

    def __init__(self):
        self.tabs = {}
        self.error = None
        self.opened = []

    def client(self, info):
        return self

    def open_by_key(self, key):
        self.opened.append(key)
        if self.error:
            raise self.error
        return self

    def worksheets(self):
        return [FakeWorksheet(key, str(key), records) for key, records in self.tabs.items() if isinstance(key, int)]

    def worksheet(self, title):
        return FakeWorksheet(0, title, self.tabs[title])


@override_settings(BACKGROUND_JOBS_ENABLED=True)
class SheetCase(AdminToolTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.connection.allow_sheet_sync = True
        self.connection.save(update_fields=["allow_sheet_sync"])
        self.sheets = FakeSheets()
        credentials = SimpleNamespace(is_configured=True, get_credentials_info=lambda: {"type": "service_account"})
        stack = ExitStack()
        for path in CREDENTIAL_PATHS:
            stack.enter_context(patch(f"{path}.load", return_value=credentials))
        stack.enter_context(patch("gspread.service_account_from_dict", side_effect=self.sheets.client))
        # Tests edit the fake sheet between previews; the preview's short read cache has its own test.
        stack.enter_context(patch("apps.mcp_server.services.tools.sheets.common.PREVIEW_READ_SECONDS", 0))
        self.addCleanup(stack.close)

    def last_call(self, tool):
        return McpCallLog.objects.filter(tool=tool).latest("created_at")

    def assert_no_secret(self, *values):
        for value in values:
            self.assertNotIn(SHEET_ID, str(value))
            self.assertNotIn("secretSheet", str(value))
