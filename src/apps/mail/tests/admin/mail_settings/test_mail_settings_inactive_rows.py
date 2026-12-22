"""Notification Delivery edit with no active config edits one row and never 500s."""

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.core.models import AWSCredentialConfig, EmailServiceConfig
from apps.event.tests.helpers import make_admin

URL = "/admin/mail/settings/edit/"


def _data(aws_active=False):
    data = {
        "email-name": "Default",
        "email-provider": "ses",
        "email-from_name": "Sender",
        "email-from_email": "noreply@example.org",
        "aws-name": "Default",
        "aws-access_key_id": "",
        "aws-secret_access_key": "",
        "aws-default_region": "us-west-2",
        "aws-sms_message_template": "",
    }
    if aws_active:
        data["aws-is_active"] = "on"
    return data


@override_settings(AWS_CREDENTIALS_REQUIRE_SECRETS_MANAGER=True, ADMIN_REQUIRE_CONFIRMATION=False)
class InactiveConfigRowsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.client.force_login(make_admin(email="staff-delivery@example.com"))

    def test_repeated_saves_reuse_one_row(self):
        for _ in range(3):
            self.assertEqual(self.client.post(URL, _data()).status_code, 302)
        self.assertEqual(AWSCredentialConfig.objects.count(), 1)
        self.assertEqual(EmailServiceConfig.objects.count(), 1)

    def test_enabling_aws_without_secret_reference_shows_an_error(self):
        response = self.client.post(URL, _data(aws_active=True))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Secrets Manager reference")
        self.assertFalse(AWSCredentialConfig.objects.filter(is_active=True).exists())
