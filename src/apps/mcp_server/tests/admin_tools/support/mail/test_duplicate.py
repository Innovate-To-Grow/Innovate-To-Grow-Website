from unittest.mock import patch

from django.contrib import admin
from django.db import transaction
from django.urls import reverse

from apps.core.models import EmailServiceConfig
from apps.mail.models import EmailCampaign
from apps.mail.services.campaign.content.retry_reasons import RetryReason, RetryRefused
from apps.mail.tests.admin.campaign.views import retry_duplicate_helpers as fixtures
from apps.mcp_server.tests.helpers import decide

from ..workflows import EXECUTE, WorkflowTests, args

DUP = "campaign.duplicate"


class DuplicateTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.config = EmailServiceConfig.objects.create(
            name="Reviewed SES", is_active=True, provider="ses", from_email="retry-a@example.org", from_name="I2G"
        )
        self.campaign, _, self.contact = fixtures.RetryDuplicateViewTestCase.evidence(self)
        self.pk = str(self.campaign.pk)
        self.retry = {"pk": self.pk, "audience": "retry", "retry_address": "one@example.com"}

    def test_both_admin_copy_modes_and_validation(self):
        for audience in ("same", "manual"):
            data = self.apply(DUP, pk=self.pk, audience=audience, name="Another invitation")
            obj = EmailCampaign.objects.get(pk=data["pk"])
            self.assertEqual(obj.manual_emails, self.campaign.manual_emails if audience == "same" else "")
            self.assertEqual((obj.name, obj.status), ("Another invitation", "draft"))
        self.assertIn("retry_address", self.refused(DUP, pk=self.pk, audience="retry"))
        self.assertIn("eligible", self.refused(DUP, **dict(self.retry, retry_address="other@example.com")))
        with patch.object(admin.site._registry[EmailCampaign], "has_add_permission", return_value=False):
            self.assertIn("add", self.refused(DUP, **self.retry))

    def test_one_address_retry_uses_verified_delivery_snapshot_once(self):
        preview = self.inspect(DUP, **self.retry)
        self.assertNotIn("retry_delivery_snapshot", preview)
        self.assertEqual(preview["retry_from_email"], self.config.from_email)
        result = self.apply(DUP, **self.retry)
        self.assertTrue(result["created"])
        retry = EmailCampaign.objects.get(pk=result["pk"])
        self.assertEqual(retry.retry_address, "one@example.com")
        self.assertEqual(retry.manual_emails, retry.retry_address)
        self.assertEqual(retry.retry_sending_provider, "ses")
        self.assertIn("cannot be duplicated", self.refused(DUP, pk=str(retry.pk), audience="same"))
        self.assertFalse(self.apply(DUP, **self.retry)["created"])
        self.assertEqual(EmailCampaign.objects.filter(retry_source_campaign=self.campaign).count(), 1)

    def test_changed_sender_or_revoked_contact_prevents_retry(self):
        data = args(DUP, **self.retry)
        decide(self.ok(EXECUTE, data), self.admin)
        EmailServiceConfig.objects.filter(pk=self.config.pk).update(from_email="other@example.org")
        self.assertIn("changed", self.fails(EXECUTE, data))
        self.contact.subscribe = False
        self.contact.save()
        self.assertIn("eligible", self.fails(EXECUTE, data))
        self.assertFalse(EmailCampaign.objects.filter(retry_source_campaign=self.campaign).exists())

    def test_browser_and_mcp_copy_the_same_message_address_and_sender(self):
        self.client.force_login(self.admin)
        url = reverse("admin:mail_emailcampaign_duplicate_campaign_action", args=[self.pk])
        fields = (
            "name",
            "status",
            "body",
            "subject",
            "audience_type",
            "manual_emails",
            "retry_source_campaign_id",
            "retry_address",
            "retry_sending_provider",
            "retry_from_email",
        )
        drafts = EmailCampaign.objects.exclude(pk=self.pk).values(*fields)
        with transaction.atomic():
            response = self.client.get(url, {"retry_address": self.retry["retry_address"]})
            data = {
                "name": "Retry",
                "audience": "retry",
                "retry_address": self.retry["retry_address"],
                "retry_delivery_snapshot": response.context["retry_delivery_snapshot"],
            }
            self.assertEqual(self.client.post(url, data).status_code, 302)
            expected = drafts.get()
            transaction.set_rollback(True)
        self.apply(DUP, **self.retry, name="Retry")
        self.assertEqual(drafts.get(), expected)

    def test_refused_sender_route(self):
        with patch(
            "apps.mail.services.campaign.content.copy_review._retry_sending_context",
            return_value={"route_problem": "Rejected provider"},
        ):
            self.assertIn("Rejected provider", self.refused(DUP, **self.retry))

    def test_admin_and_mcp_never_return_unrecognized_retry_diagnostics(self):
        self.client.force_login(self.admin)
        url = reverse("admin:mail_emailcampaign_duplicate_campaign_action", args=[self.pk])
        private = "private transport diagnostics"
        refusal = RetryRefused(private)
        self.assertNotIn(private, str(refusal))
        # Even if an exception later carries diagnostics, only its public reason may be shown.
        refusal.args = (private,)
        with patch("apps.mail.services.campaign.content.copy_review.assert_alternate_retry_route", side_effect=refusal):
            page = self.client.get(url, {"retry_address": self.retry["retry_address"]})
            self.assertContains(page, RetryReason.UNAVAILABLE.value)
            self.assertNotContains(page, private)
            error = self.refused(DUP, **self.retry)
            self.assertIn(RetryReason.UNAVAILABLE.value, error)
            self.assertNotIn(private, error)
        with patch("apps.mail.services.campaign.content.copy_review.create_retry_campaign", side_effect=refusal):
            response = self.client.post(url, {"audience": "retry", "retry_address": self.retry["retry_address"]})
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.content.decode(), RetryReason.UNAVAILABLE.value)
            error = self.approved_fails(EXECUTE, args(DUP, **self.retry))
            self.assertIn(RetryReason.UNAVAILABLE.value, error)
            self.assertNotIn(private, error)
        self.assertFalse(EmailCampaign.objects.filter(retry_source_campaign=self.campaign).exists())
