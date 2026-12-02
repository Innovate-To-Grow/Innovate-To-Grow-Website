"""The signed sending-method snapshot a retry draft is created against: no draft without a fresh, matching review."""

from django.core import signing
from django.test import TestCase

from apps.core.models import EmailServiceConfig
from apps.mail.models import EmailCampaign
from apps.mail.services.campaign.content.retry import RetryRefused
from apps.mail.services.campaign.content.retry_delivery import (
    RETRY_SNAPSHOT_SALT,
    delivery_config_for_campaign,
    retry_delivery_snapshot,
    retry_delivery_snapshot_token,
)


class RetryDeliverySnapshotTests(TestCase):
    def setUp(self):
        self.config = EmailServiceConfig.objects.create(
            name="Reviewed", is_active=True, provider="ses", from_email="retry@example.org", from_name="I2G"
        )

    def snapshot(self, token):
        return retry_delivery_snapshot(rejected_sender_provider=None, expected_token=token)

    def test_a_fresh_review_pins_the_active_method(self):
        snapshot = self.snapshot(retry_delivery_snapshot_token(self.config))
        self.assertEqual(snapshot["retry_email_config"], self.config)
        self.assertEqual(
            (snapshot["retry_sending_provider"], snapshot["retry_from_email"], snapshot["retry_from_name"]),
            ("ses", "retry@example.org", "I2G"),
        )

    def test_no_token_is_offered_for_an_inactive_or_unsaved_method(self):
        self.assertEqual(retry_delivery_snapshot_token(EmailServiceConfig(provider="ses", is_active=True)), "")
        self.config.is_active = False
        self.assertEqual(retry_delivery_snapshot_token(self.config), "")

    def test_a_missing_review_is_refused(self):
        with self.assertRaisesMessage(RetryRefused, "Reload the retry page"):
            self.snapshot("")

    def test_a_forged_or_differently_salted_review_is_refused(self):
        token = retry_delivery_snapshot_token(self.config)
        forged = signing.dumps({"provider": "smtp"}, salt="another-salt", compress=True)
        for value in (token[:-2] + "xx", forged, "not-a-token"):
            with self.subTest(value=value[:12]), self.assertRaisesMessage(RetryRefused, "snapshot is invalid"):
                self.snapshot(value)

    def test_a_method_changed_since_the_review_is_refused(self):
        token = retry_delivery_snapshot_token(self.config)
        self.config.from_email = "changed@example.org"
        self.config.save(update_fields=["from_email", "updated_at"])
        with self.assertRaisesMessage(RetryRefused, "sending method changed"):
            self.snapshot(token)

    def test_a_validly_signed_but_different_payload_is_refused(self):
        token = signing.dumps({"provider": "ses"}, salt=RETRY_SNAPSHOT_SALT, compress=True)
        with self.assertRaisesMessage(RetryRefused, "sending method changed"):
            self.snapshot(token)

    def test_without_an_active_method_no_draft_is_possible(self):
        token = retry_delivery_snapshot_token(self.config)
        EmailServiceConfig.objects.update(is_active=False)
        with self.assertRaisesMessage(RetryRefused, "active sending method"):
            self.snapshot(token)


class DeliveryConfigForCampaignTests(TestCase):
    def test_a_retry_without_its_snapshot_is_refused(self):
        source = EmailCampaign.objects.create(subject="Source", audience_type="manual", manual_emails="a@example.com")
        retry = EmailCampaign(subject="Retry", retry_source_campaign=source, retry_address="a@example.com")
        with self.assertRaisesMessage(RetryRefused, "no sending-method snapshot"):
            delivery_config_for_campaign(retry)
