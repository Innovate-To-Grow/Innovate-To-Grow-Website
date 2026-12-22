from unittest.mock import patch
from uuid import uuid4

from django.contrib import admin
from django.test import override_settings

from apps.core.models import BackgroundJob
from apps.mail.models import EmailCampaign
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.tests.helpers import McpTestClient, decide, make_connection, make_token

from .support import DeliveryCase

WRITES = ("send_email_campaign", "send_sms_campaign", "sync_registration_sheet")


class AccessTests(DeliveryCase):
    def setUp(self):
        super().setUp()
        self.draft = EmailCampaign.objects.create(
            subject="I2G", body="Invitation", audience_type="manual", manual_emails="admin@example.org"
        )
        self.target = {"campaign_id": str(self.draft.pk), "channel": "email"}

    def client_for(self, **kwargs):
        return McpTestClient(make_token(make_connection(self.admin, **kwargs)))

    def test_only_full_opted_in_connections_can_discover_or_call_outbound_writes(self):
        for client in (
            self.client_for(),
            self.client_for(access_level="write", allow_delivery=True),
            self.client_for(access_level="read"),
        ):
            names = {t["name"] for t in client.post("tools/list").json()["result"]["tools"]}
            self.assertIn("get_campaign_status", names)
            self.assertIn("get_registration_sheet_status", names)
            for write in WRITES:
                self.assertNotIn(write, names)
                refusal, is_error = client.call_json(write)
                self.assertTrue(is_error)
                # It says where the opt-in is (F-23), by the name the consent page gives it (D-3, D-9).
                self.assertIn(
                    "campaign sends, ticket and test emails, and registration sheet sync on the I2G Admin consent page",
                    refusal,
                )
                self.assertEqual(McpCallLog.objects.latest("created_at").status, McpCallLog.Status.DENIED)

    def test_writes_wait_for_an_admin_and_advertise_destructive_open_world(self):
        tools = {t["name"]: t for t in self.mcp.post("tools/list").json()["result"]["tools"]}
        for write in WRITES:
            tool = tools[write]
            self.assertNotIn("confirmation_code", tool["inputSchema"]["properties"])
            self.assertFalse(tool["annotations"]["readOnlyHint"])
            self.assertTrue(tool["annotations"]["destructiveHint"])
            self.assertTrue(tool["annotations"]["openWorldHint"])
            self.assertFalse(tool["annotations"]["idempotentHint"])

    def test_admin_hooks_and_visibility_are_rechecked(self):
        args = self.ok("get_campaign_status", self.target)["send_arguments"]
        model_admin = admin.site._registry[EmailCampaign]
        with (
            patch.object(model_admin, "has_change_permission", side_effect=[True, False]),
            patch.object(model_admin, "has_view_or_change_permission", return_value=True),
        ):
            self.assertIn("does not allow", self.approved_fails("send_email_campaign", args))
        with patch.object(model_admin, "get_queryset", return_value=EmailCampaign.objects.none()):
            self.assertIn("unavailable", self.fails("get_campaign_status", self.target))
            self.assertIn("unavailable", self.fails("send_email_campaign", args))
        self.assertFalse(BackgroundJob.objects.exists())

    def test_cross_connection_revision_and_invalid_target(self):
        args = self.ok("get_campaign_status", self.target)["send_arguments"]
        other = self.client_for(allow_delivery=True)
        refusal, is_error = other.call_json("send_email_campaign", args)
        # Nothing changed: the revision is bound to the connection that read it, and the answer says so (R2-F-13).
        self.assertTrue(is_error)
        self.assertIn("or this revision came from another connection. Run get_campaign_status on this", refusal)
        self.assertIn("changed", self.fails("send_email_campaign", {**args, "revision": []}))
        self.assertIn("Unknown argument 'override'", self.fails("send_email_campaign", {**args, "override": True}))
        self.assertIn("UUID", self.fails("send_email_campaign", {**args, "campaign_id": False}))
        self.assertIn("unavailable", self.fails("send_email_campaign", {**args, "campaign_id": str(uuid4())}))
        self.assertFalse(BackgroundJob.objects.exists())

    def test_never_falls_back_to_in_process_delivery(self):
        args = self.ok("get_campaign_status", self.target)["send_arguments"]
        with override_settings(BACKGROUND_JOBS_ENABLED=False):
            self.assertIn("Background jobs", self.fails("send_email_campaign", args))
        decide(self.ok("send_email_campaign", args), self.admin)
        with override_settings(BACKGROUND_JOBS_ENABLED=False):
            self.assertIn("Background jobs", self.fails("send_email_campaign", args))
        self.assertFalse(BackgroundJob.objects.exists())
