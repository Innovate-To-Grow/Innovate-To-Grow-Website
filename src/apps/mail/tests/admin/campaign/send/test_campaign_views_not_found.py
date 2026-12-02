"""Campaign admin views answer 404 for a missing campaign, and the confirmation ignores whitespace runs."""

import uuid
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.event.tests.helpers import make_superuser
from apps.mail.models import EmailCampaign
from apps.mail.tests.admin.campaign.send.test_campaign_send_confirmation import _make_email_config

EMAIL_URLS = (
    "admin:mail_emailcampaign_send_status_json",
    "admin:mail_emailcampaign_send_status",
    "admin:mail_emailcampaign_preview_recipients",
    "admin:mail_emailcampaign_send_confirm",
)
SMS_URLS = (
    "admin:mail_smscampaign_send_status_json",
    "admin:mail_smscampaign_preview_recipients",
    "admin:mail_smscampaign_send_confirm",
)


class CampaignViewsNotFoundTests(TestCase):
    def setUp(self):
        make_superuser()
        self.client.login(username="admin@example.com", password="testpass123")

    def test_missing_or_malformed_campaign_is_404(self):
        for names in (EMAIL_URLS, SMS_URLS):
            for name in names:
                for object_id in (str(uuid.uuid4()), "not-a-uuid"):
                    with self.subTest(name=name, object_id=object_id):
                        response = self.client.get(reverse(name, args=[object_id]))
                        self.assertEqual(response.status_code, 404)


@override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
class ConfirmationWhitespaceTests(TestCase):
    def setUp(self):
        make_superuser()
        self.client.login(username="admin@example.com", password="testpass123")

    @patch("apps.mail.admin.campaign.views.send.CampaignSendMixin._background_send")
    def test_double_space_name_accepts_the_displayed_text(self, mock_bg):
        campaign = EmailCampaign.objects.create(
            name="Spring  Newsletter", subject="Spring  Newsletter", body="x", audience_type="all_members"
        )
        url = reverse("admin:mail_emailcampaign_send_confirm", args=[campaign.pk])
        response = self.client.post(url, {"confirmation_text": "Spring Newsletter"})
        self.assertEqual(response.status_code, 302)
        mock_bg.assert_called_once()

    def test_page_script_normalises_whitespace(self):
        _make_email_config()
        campaign = EmailCampaign.objects.create(
            name="Spring  Text", subject="Spring  Text", body="x", audience_type="all_members"
        )
        response = self.client.get(reverse("admin:mail_emailcampaign_send_confirm", args=[campaign.pk]))
        self.assertContains(response, "split(/\\s+/)")
