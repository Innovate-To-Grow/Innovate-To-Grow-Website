from unittest.mock import patch

from django.contrib import admin
from django.test import override_settings
from django.urls import reverse

from apps.event.models import Event, RegistrationSheetSyncConfig
from apps.event.services import registration_sheet_sync as sync
from apps.event.tests.helpers import make_event
from apps.mcp_server.models import McpApproval
from apps.mcp_server.services.tools.core.approvals import DECISION_URL

from .. import decide
from ..workflows import EXECUTE, PREVIEW, WorkflowTests, args

LAYOUT = "registration.sheet_layout"
SETTINGS = "registration.sheet_settings"
INSPECT = "registration.sheet_preview"


class RegistrationTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.opt_in()
        self.schedule = self.enterContext(patch.object(sync, "schedule_registration_sync"))
        self.event = make_event(registration_sheet_id="mock-sheet", registration_sheet_gid=1)
        self.pk = str(self.event.pk)
        self.schedule.reset_mock()
        self.info = {
            "fingerprint": "reviewed",
            "conflicts": [],
            "requires_adoption": False,
            "canvas": [["private sheet cell"]],
            "counts": {"added": 1},
        }
        self.read = self.enterContext(patch.object(sync, "inspect_registration_sheet", return_value=self.info))

    def test_live_preview_and_save_scheduling(self):
        values = {"spreadsheet": "new-mock", "worksheet_id": 4, "field_0_column": "D", "sync_mode": "manual"}
        result = self.inspect(INSPECT, pk=self.pk, values=values)
        self.assertNotIn("private sheet cell", str(result))
        self.assertEqual(self.read.call_args.args[0].registration_sheet_id, "new-mock")
        self.assertTrue(self.read.call_args.kwargs["include_tabs"])
        self.schedule.assert_not_called()
        self.event.refresh_from_db()
        self.assertEqual(self.event.registration_sheet_id, "mock-sheet")
        self.assertTrue(self.apply(SETTINGS, pk=self.pk, values=values)["saved"])
        self.event.refresh_from_db()
        self.assertEqual(self.event.registration_sheet_gid, 4)
        self.assertEqual(self.event.registration_sheet_id, "new-mock")
        config = RegistrationSheetSyncConfig.objects.get(event=self.event)
        self.assertEqual(config.sync_mode, "manual")
        self.assertIn(4, config.column_mappings.values())
        self.schedule.assert_called_once()

    def test_preview_settings_can_be_submitted_as_values(self):
        preview = self.inspect(INSPECT, pk=self.pk, values={"field_0_enabled": False, "field_1_column": "D"})
        values = preview["settings"]
        self.assertEqual(values.keys(), {field["name"] for field in preview["fields"]})
        self.assertIs(values["field_0_enabled"], False)
        self.assertIs(values["field_1_enabled"], True)
        self.assertEqual(values["field_1_column"], 4)
        self.assertTrue(self.apply(SETTINGS, pk=self.pk, values=values)["saved"])
        self.assertEqual(self.inspect(INSPECT, pk=self.pk)["settings"], values)

    def test_details_are_explicit_and_paged_with_the_same_admin_permissions(self):
        self.info.update(
            connection={"sheet_id": "mock-sheet"},
            canvas={"rows": [["cell"] * 30 for _ in range(11)], "columns": 30},
            legacy_matches=[{"row": 2, "ticket_code": "fixture", "registration_id": "reg", "hidden": "not rendered"}],
            stale_rows=[],
        )
        self.assertNotIn("canvas", self.inspect(INSPECT, pk=self.pk)["sheet"])
        page = self.inspect(INSPECT, pk=self.pk, details="canvas", column_offset=25)
        self.assertEqual(page["canvas"]["rows"], [["cell"] * 5 for _ in range(10)])
        self.assertEqual(page["next_offset"], 10)
        self.assertIsNone(page["next_column_offset"])
        details = self.inspect(INSPECT, pk=self.pk, details="migration")
        self.assertEqual(details["legacy_matches"], [{"row": 2, "ticket_code": "fixture", "registration_id": "reg"}])
        self.assertFalse(self.read.call_args.kwargs["include_tabs"])
        with patch.object(admin.site._registry[Event], "has_change_permission", return_value=False):
            self.assertIn("change", self.fails(PREVIEW, args(INSPECT, pk=self.pk, details="canvas")))

    def test_same_connection_and_field_validation(self):
        self.assertIn("disabled", self.refused(SETTINGS, pk=self.pk, values={"unknown": 1}))
        self.assertIn(
            "Google Sheets", self.refused(SETTINGS, pk=self.pk, values={"spreadsheet": "https://other.example.com"})
        )
        self.read.side_effect = sync.RegistrationSyncError("Do not expose provider key")
        error = self.fails(PREVIEW, args(INSPECT, pk=self.pk))
        self.assertNotIn("provider key", error)
        with patch.object(admin.site._registry[Event], "has_view_permission", return_value=False):
            self.assertIn("cannot view", self.refused(SETTINGS, pk=self.pk, values={"spreadsheet": "new"}))
        Event.objects.filter(pk=self.pk).update(registration_sheet_id="")
        self.assertIsNone(self.inspect(INSPECT, pk=self.pk)["sheet"])
        self.assertIn("connection", self.refused(LAYOUT, pk=self.pk, action="rebuild"))
        self.schedule.assert_not_called()

    @patch.object(sync, "create_registration_worksheet", return_value=42)
    def test_fingerprint_change_prevents_approved_overwrite(self, create):
        payload = args(LAYOUT, pk=self.pk, action="rebuild")
        decide(self.ok(EXECUTE, payload), self.admin)
        create.assert_not_called()
        self.info["fingerprint"] = "changed"
        self.assertIn("reviewed data changed", self.fails(EXECUTE, payload))
        create.assert_not_called()
        self.apply(LAYOUT, pk=self.pk, action="create")
        create.assert_called_once_with(self.event, expected_fingerprint="changed")

    @patch.object(sync, "sync_registrations_to_sheet", return_value=3)
    def test_adopt_and_surface_safe_errors(self, adopt):
        params = args(LAYOUT, pk=self.pk, action="adoption")
        self.assertIn("unambiguous", self.fails(EXECUTE, params))
        self.info["requires_adoption"] = True
        self.apply(LAYOUT, pk=self.pk, action="adoption")
        adopt.assert_called_once_with(self.event, adopt_legacy=True, expected_fingerprint="reviewed")
        adopt.side_effect = sync.RegistrationSyncError("mock provider error")
        self.assertIn("check the sheet", self.approved_fails(EXECUTE, params).lower())

    @patch.object(sync, "review_column_order")
    @patch.object(sync, "reorder_registration_columns")
    def test_blockers_and_validation(self, reorder, review):
        self.assertIn("field keys", self.refused(LAYOUT, pk=self.pk, action="reorder"))
        self.assertIn("row and column", self.refused(LAYOUT, pk=self.pk, action="move"))
        params = {"action": "reorder", "order": ["status", "registration_id"], "pk": self.pk}
        review.side_effect = sync.RegistrationSyncError("provider error")
        self.assertIn("Cannot review", self.refused(LAYOUT, **params))
        review.side_effect = None
        review.return_value = {"warnings": [], "blockers": ["occupied"], "fingerprint": "new"}
        self.assertIn("occupied", self.refused(LAYOUT, **params))
        review.return_value["blockers"] = []
        reorder.return_value = "D4"
        self.apply(LAYOUT, **params)
        reorder.assert_called_once_with(self.event, order=params["order"], expected_fingerprint="new")

    @override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
    @patch.object(sync, "review_table_move", return_value={"warnings": ["Other data"], "fingerprint": "snapshot"})
    @patch.object(sync, "move_registration_table", return_value="D4")
    def test_move_requires_browser_backup_and_warning_checkboxes(self, move, review):
        payload = args(LAYOUT, action="move", pk=self.pk, row=4, column=4)
        first = self.ok(EXECUTE, payload)
        approval = McpApproval.objects.get(pk=first["approval_id"])
        self.client.force_login(self.admin)
        url = reverse(DECISION_URL, args=[approval.pk])
        self.assertContains(self.client.get(url), "backup_acknowledged")
        post = {"decision": "approve", "confirmation_word": "approve"}
        for key in ["backup_acknowledged", "warnings_acknowledged"]:
            self.client.post(url, post)
            approval.refresh_from_db()
            self.assertEqual(approval.status, McpApproval.Status.PENDING)
            post[key] = "on"
        self.client.post(url, post)
        move.assert_not_called()
        self.ok(EXECUTE, payload)
        move.assert_called_once_with(self.event, to_row=4, to_column=4, expected_fingerprint="snapshot")
