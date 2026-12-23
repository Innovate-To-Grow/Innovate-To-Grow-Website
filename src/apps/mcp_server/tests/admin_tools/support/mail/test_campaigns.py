from unittest.mock import patch

from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.urls import reverse

from apps.mail.admin.sms_settings import opt_outs
from apps.mail.models import EmailCampaign, SmsCampaign, SmsOptOut
from apps.mail.services.sms.policy.opt_out_sync import SyncResult
from apps.mcp_server.services.operations.adapters.campaigns import services
from apps.mcp_server.tests.helpers import decide

from ..workflows import EXECUTE, PREVIEW, WorkflowTests, args


class PreviewTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.campaign = EmailCampaign.objects.create(
            name="Welcome",
            subject="Hello",
            body="Check-in",
            audience_type="manual",
            manual_emails="one@example.org\ntwo@example.org",
        )
        self.pk = str(self.campaign.pk)

    def test_both_email_preview_renderers_match_admin(self):
        self.client.force_login(self.admin)
        data = self.inspect("campaign.email_preview", pk=self.pk)
        self.assertEqual(data["count"], 2)
        self.assertEqual(data["subject"], "Hello")
        self.assertEqual(data["html"], services.render_preview(self.campaign)["html"])
        self.assertEqual(self.inspect("campaign.email_preview", pk=self.pk, skipped_only=True)["recipients"], [])
        for fmt in ("html", "plain"):
            values = {"body": "hello <b>hi</b>", "body_format": fmt}
            expected = self.client.post(
                reverse("admin:mail_emailcampaign_inline_preview"), {**values, "include_unsubscribe_header": "on"}
            )
            rendered = self.inspect("campaign.render", **values, unsubscribe=True)
            self.assertEqual(rendered["html"], expected.content.decode())

    def test_sms_preview_includes_cost_and_sample_without_delivery(self):
        sms = SmsCampaign.objects.create(
            name="Join", message="See you", audience_type="manual", manual_phones="+12095550120"
        )
        result = self.inspect("campaign.sms_preview", pk=str(sms.pk))
        self.assertIn("See you", result["preview_message"])
        self.assertEqual(result["sms_estimate"]["recipients"], 1)
        self.assertEqual(result["recipients"][0]["phone"], "+12095550120")

    def test_gmail_requires_draft_and_still_eligible_message_at_execution(self):
        item = {"message_id": "25", "has_html": True, "subject": "Invite"}
        data = {"pk": self.pk, "message_id": "25"}
        with (
            patch.object(services, "resolve_gmail_mailbox", return_value="Test"),
            patch.object(services, "list_recent_sent_messages", return_value=[item]) as recent,
            patch(
                "apps.mail.services.campaign.gmail_import.fetch_message_html_fragment", return_value="<p>Event!</p>"
            ) as fetch,
        ):
            self.assertEqual(self.inspect("campaign.gmail", pk=self.pk, refresh=True)["messages"], [item])
            self.assertIn("eligible", self.refused("campaign.gmail_import", **dict(data, message_id="23")))
            call = args("campaign.gmail_import", **data)
            decide(self.ok(EXECUTE, call), self.admin)
            recent.return_value = []
            self.assertIn("eligible", self.fails(EXECUTE, call))
            fetch.assert_not_called()
            recent.return_value = [item]
            again = self.ok(EXECUTE, call)
            self.assertEqual(again["status"], "approval_required")
            fetch.assert_not_called()
            decide(again, self.admin)
            self.assertTrue(self.ok(EXECUTE, call)["imported"])
            self.campaign.refresh_from_db()
            self.assertIn("<p>Event!</p>", self.campaign.body)
            fetch.side_effect = services.GmailImportError("Provider refused")
            self.assertIn("Gmail refused", self.approved_fails(EXECUTE, call))
        with patch.object(services, "resolve_gmail_mailbox", side_effect=services.GmailImportError("hidden")):
            self.assertIn("mailbox", self.fails(PREVIEW, args("campaign.gmail", pk=self.pk)))
        EmailCampaign.objects.filter(pk=self.pk).update(status="sent")
        self.assertIn("Only draft", self.fails(PREVIEW, args("campaign.gmail", pk=self.pk)))

    def test_opt_out_sync_requires_consent_and_history(self):
        self.assertIn("opt-ins", self.refused("sms.sync_opt_outs"))
        self.opt_in()
        result = SyncResult(status="success", listed=2, added=1, cleared=0)
        with patch.object(opt_outs, "sync_opt_outs", return_value=result) as sync:
            self.inspect("sms.sync_opt_outs")
            sync.assert_not_called()
            self.assertEqual(self.apply("sms.sync_opt_outs")["listed"], 2)
            sync.assert_called_once()
        self.assertTrue(LogEntry.objects.filter(user=self.admin, change_message__contains="Synced SMS").exists())
        with patch.object(type(admin.site._registry[SmsOptOut]), "_has_app_access", return_value=False):
            self.assertTrue(self.refused("sms.sync_opt_outs"))
