"""The sheet-sync page's live preview: the preview card for the unsaved form, read only, behind the change permission."""

import copy
from types import SimpleNamespace
from unittest.mock import ANY, patch

from django.conf import settings
from django.contrib import admin
from django.contrib.messages import get_messages
from django.urls import resolve, reverse
from rest_framework.test import APIClient

from apps.core.services.request_limits.classification.scopes import classify_route
from apps.event.models import Event, RegistrationSheetSyncConfig
from apps.event.services import registration_sheet_sync as sync_api
from apps.event.services.registration_sheet_sync.preview.layout import sheet_layout
from apps.event.services.registration_sheet_sync.worksheet.snapshot import SheetSnapshot
from apps.event.tests.admin.sheet_sync.test_registration_sheet_sync_admin import (
    PREVIEW,
    _RegistrationSheetSyncAdminCase,
)
from apps.event.tests.helpers import make_member
from apps.event.tests.services.registration_sheet.managed.sheet_fakes import api_error

TAB = {"is_grid": True, "rows": 1000, "columns": 30, "last_letter": "AD", "hidden": False, "backup": False}


def preview_with_map():
    """PREVIEW with the map of a 30-column tab whose only content is a title in A1, and two tabs."""
    snapshot = SheetSnapshot(7, "Registrations", [["Fall 2026 registrations"]], 1000, 30, [], [])
    column = {"key": "first_name", "label": "First Name", "current_label": "", "column": 31, "action": "bind"}
    plan = SimpleNamespace(columns=[column], bindings={"first_name": 31}, counts={"added": 1}, managed=False)
    tabs = [
        {
            **TAB,
            "gid": 7,
            "title": "Registrations",
            "selected": True,
            "managed_by": "",
            "header": ["Fall 2026 registrations"],
        },
        {
            **TAB,
            "gid": 43,
            "title": "Spring 2026",
            "selected": False,
            "managed_by": "another event",
            "header": ["Order"],
        },
    ]
    for tab in tabs:
        tab.update(more_labels=0, header_read=True)
    return {
        **copy.deepcopy(PREVIEW),
        "existing_columns": [{"column": 1, "letter": "A", "label": "Fall 2026 registrations"}],
        "layout": sheet_layout(snapshot, plan, 1, {"first_name": "First Name"}),
        "worksheets": {"tabs": tabs, "header_row": 1, "error": ""},
    }


class RegistrationSheetLivePreviewTest(_RegistrationSheetSyncAdminCase):
    def setUp(self):
        super().setUp()
        self.preview_url = reverse("admin:event_event_sheet_sync_preview", args=[self.event.pk])
        self.inspect.return_value = preview_with_map()

    def live_data(self, **overrides):
        data = self.settings_data(**overrides)
        del data["action"]
        return data

    def test_unsaved_settings_are_previewed_and_nothing_is_saved(self):
        response = self.client.post(
            self.preview_url, self.live_data(spreadsheet="draft-sheet", worksheet_id="9", header_row="2")
        )
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "admin/event/event/_sheet_sync_preview.html")
        self.assertTemplateNotUsed(response, "admin/event/event/sheet_sync.html")
        self.inspect.assert_called_once_with(ANY, config=ANY, include_tabs=True)
        draft_event, draft_config = self.inspect.call_args.args[0], self.inspect.call_args.kwargs["config"]
        self.assertEqual((draft_event.registration_sheet_id, draft_event.registration_sheet_gid), ("draft-sheet", 9))
        self.assertEqual(draft_config.header_row, 2)
        self.event.refresh_from_db()
        self.assertEqual((self.event.registration_sheet_id, self.event.registration_sheet_gid), ("test-sheet", 7))
        self.assertFalse(RegistrationSheetSyncConfig.objects.filter(event=self.event).exists())
        self.assertEqual(list(get_messages(response.wsgi_request)), [])
        self.scheduler.assert_not_called()
        self.sync.assert_not_called()
        self.create.assert_not_called()

    def test_card_shows_the_map_warning_and_tabs(self):
        response = self.client.post(self.preview_url, self.live_data())
        self.assertContains(response, "Shows the settings below as they are now, unsaved.")
        self.assertContains(response, "Where new registrations go")
        self.assertContains(response, "Sync would start at AE — 29 blank columns before it.", count=2)
        self.assertContains(response, 'data-preview-state="warning"')
        self.assertContains(response, "B–AD")
        self.assertContains(response, "Tabs in this spreadsheet")
        self.assertContains(response, 'data-use-worksheet="43"')
        self.assertNotContains(response, 'data-use-worksheet="7"')
        self.assertContains(response, "Managed by another event")
        self.assertContains(response, '<option value="A">Fall 2026 registrations</option>')
        self.assertNotContains(response, "<html")

    def test_tab_list_is_kept_when_the_page_asks_for_no_new_one(self):
        self.inspect.return_value = {**preview_with_map(), "worksheets": None}
        response = self.client.post(self.preview_url, {**self.live_data(), "live_tabs": "0"})
        self.inspect.assert_called_once_with(ANY, config=ANY, include_tabs=False)
        self.assertContains(response, "data-tabs-kept")
        self.assertNotContains(response, "Tabs in this spreadsheet")

    def test_invalid_settings_answer_400_without_reading_the_sheet(self):
        response = self.client.post(self.preview_url, self.live_data(header_row="0"))
        self.assertContains(response, "Correct these settings to update the preview:", status_code=400)
        self.assertContains(response, "Header row: Ensure this value is greater than or equal to 1.", status_code=400)
        self.inspect.assert_not_called()

    def test_blank_spreadsheet_asks_for_one_without_reading(self):
        response = self.client.post(self.preview_url, self.live_data(spreadsheet=""))
        self.assertContains(response, "Enter a spreadsheet URL or ID to see where registrations would go.")
        self.assertContains(response, 'data-preview-state="empty"')
        self.inspect.assert_not_called()

    def test_quota_refusal_answers_429_with_retry_after(self):
        refused = sync_api.RegistrationSyncError("Unable to inspect registration worksheet: quota")
        refused.__cause__ = api_error("Quota exceeded", 429)
        self.inspect.side_effect = refused
        response = self.client.post(self.preview_url, self.live_data())
        self.assertContains(response, "Google is limiting reads for a moment.", status_code=429)
        self.assertEqual(response["Retry-After"], "30")

    def test_other_errors_are_shown_with_400(self):
        self.inspect.side_effect = sync_api.RegistrationSyncError("The service account cannot access this spreadsheet.")
        response = self.client.post(self.preview_url, self.live_data())
        self.assertContains(response, "cannot access this spreadsheet", status_code=400)
        self.assertContains(response, 'data-preview-state="error"', status_code=400)

    def test_post_only_staff_only_change_permission_and_csrf(self):
        self.assertEqual(self.client.get(self.preview_url).status_code, 405)
        csrf_client = APIClient(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        self.assertEqual(csrf_client.post(self.preview_url, self.live_data()).status_code, 403)
        with patch.object(type(admin.site._registry[Event]), "has_change_permission", return_value=False):
            self.assertEqual(self.client.post(self.preview_url, self.live_data()).status_code, 403)
        self.client.force_login(make_member(email="plain-live@example.com"))
        response = self.client.post(self.preview_url, self.live_data())
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])
        self.inspect.assert_not_called()

    def test_request_limiter_counts_it_as_staff_bulk_outside_the_overload_signal(self):
        # Its slow Google reads would otherwise count toward the P0-P2 latency that Smart limiting watches.
        match = resolve(self.preview_url)
        found = classify_route(match.func, match.view_name, "POST")
        self.assertEqual((found.scope, found.source), ("staff-bulk", "route"))
        self.assertEqual(settings.REQUEST_RATE_LIMITS["scopes"]["staff-bulk"]["tier"], "p3")

    def test_page_carries_the_live_panel_and_its_scripts_without_contacting_google(self):
        response = self.client.get(self.url)
        self.assertContains(response, f'data-live-preview-url="{self.preview_url}"')
        self.assertContains(response, "data-live-preview-status")
        self.assertContains(response, "A saved spreadsheet is read as this page opens.")
        self.assertContains(response, 'data-auto-load="1"')  # the saved spreadsheet is read by the browser, not here
        html = response.content.decode()
        self.assertLess(html.index("admin/js/poll-backoff.js"), html.index("registration_sheet_sync_preview.js"))
        self.inspect.assert_not_called()
        with patch.object(type(admin.site._registry[Event]), "has_change_permission", return_value=False):
            readonly = self.client.get(self.url)
            self.assertNotContains(readonly, "data-live-preview-url")
            self.assertNotContains(readonly, "data-auto-load")

    def test_preview_and_check_actions_show_the_map_and_tabs(self):
        for action in ("preview", "check_connection"):
            self.inspect.reset_mock()
            response = self.client.post(self.url, self.settings_data(action=action))
            self.assertContains(response, "Where new registrations go")
            self.assertContains(response, "Tabs in this spreadsheet")
            self.inspect.assert_called_once_with(ANY, config=ANY, include_tabs=True)
