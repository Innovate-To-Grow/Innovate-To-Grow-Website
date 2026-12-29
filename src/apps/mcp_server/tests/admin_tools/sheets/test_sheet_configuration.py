from urllib.parse import urlsplit

from django.test import override_settings

from apps.authn.models import MemberSheetSyncConfig
from apps.mcp_server.models import McpApproval
from apps.mcp_server.tests.helpers import McpTestClient, make_connection, make_token
from apps.projects.models import PastProjectsSheetConfig

from ..support.workflows import EXECUTE, WorkflowTests, args

MEMBER = "authn.MemberSheetSyncConfig"
PAST = "projects.PastProjectsSheetConfig"


class SheetConfigurationTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        MemberSheetSyncConfig.objects.all().delete()

    @override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
    def test_member_config_keeps_opt_in_and_requires_typed_review_for_replay(self):
        request = args(MEMBER + ".add", values={"google_sheet_id": "fixture-sheet", "is_enabled": True})
        self.assertIn("allow_sheet_sync", self.fails(EXECUTE, request))
        self.opt_in()
        proposal = self.ok(EXECUTE, request)
        self.assertFalse(proposal["preview"].get("finish_in_admin"))
        self.assertEqual(proposal["preview"]["google_sheet_id"], "fixture-sheet")
        self.assertIn("Queued and future member exports", proposal["preview"]["warning"])
        self.assertFalse(MemberSheetSyncConfig.objects.exists())
        url = urlsplit(proposal["approval_url"]).path
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(url), 'name="confirmation_word"')
        self.client.post(url, {"decision": "approve"})
        self.assertEqual(self.inspect("approval.status", approval_id=proposal["approval_id"])["status"], "pending")
        self.client.post(url, {"decision": "approve", "confirmation_word": "approve"})
        self.assertFalse(MemberSheetSyncConfig.objects.exists())
        other = McpTestClient(make_token(make_connection(self.admin, allow_sheet_sync=True)))
        separate, error = other.call_json(EXECUTE, request)
        self.assertFalse(error)
        self.assertEqual(separate["status"], "approval_required")
        self.assertNotEqual(separate["approval_id"], proposal["approval_id"])
        self.assertFalse(MemberSheetSyncConfig.objects.exists())
        result = self.ok(EXECUTE, request)
        self.assertEqual(str(MemberSheetSyncConfig.load().pk), result["pk"])
        self.assertIn("not editable", self.refused(MEMBER + ".change", pk=result["pk"], values={"sync_error": "x"}))
        self.assertIn(
            "read-only",
            self.fails("update_record", {"model": MEMBER, "pk": result["pk"], "values": {"worksheet_gid": 4}}),
        )

    def test_sheet_configuration_edits_recheck_the_reviewed_row(self):
        self.opt_in()
        config = PastProjectsSheetConfig.objects.create(name="Before", is_active=True, sheet_id="fixture")
        payload = args(PAST + ".change", pk=str(config.pk), values={"worksheet_name": "Replacement"})
        result = self.ok(EXECUTE, payload)
        self.client.force_login(self.admin)
        url = urlsplit(result["approval_url"]).path
        self.client.post(url, {"decision": "approve", "confirmation_word": "approve"})
        config.sheet_id = "changed-since-review"
        config.save()
        self.assertIn("reviewed data changed", self.fails(EXECUTE, payload).lower())

    def test_existing_browser_submission_still_applies_with_the_old_receipt(self):
        self.opt_in()
        config = PastProjectsSheetConfig.objects.create(name="Before", is_active=True, sheet_id="fixture")
        payload = args("past_projects.auto_sync", auto_sync_enabled=True, sync_interval_minutes=100)
        proposal = self.ok(EXECUTE, payload)
        row = McpApproval.objects.get(pk=proposal["approval_id"])
        row.preview["finish_in_admin"] = True
        row.save(update_fields=["preview"])
        self.assertEqual(self.submit(proposal), {"pk": str(config.pk), "enabled": True, "interval": 100})
        config.refresh_from_db()
        self.assertTrue(config.auto_sync_enabled)
