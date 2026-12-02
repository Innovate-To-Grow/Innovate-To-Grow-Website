"""Credential 'Activate this config' / 'Test Bedrock' admin actions act only on POST (a GET asks first)."""

from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.authn.models import Member
from apps.core.models import AWSCredentialConfig, GmailAccessAccount, GoogleCredentialConfig


class PostOnlyActivateTests(TestCase):
    def setUp(self):
        cache.clear()
        admin = Member.objects.create_user(email="activate-admin@example.com", password="x-Password-123")
        admin.is_staff = True
        admin.save()
        self.client.force_login(admin)

    def _check(self, model, name):
        first = model.objects.create(name="First", is_active=True)
        second = model.objects.create(name="Second", is_active=False)
        url = reverse(f"admin:core_{name}_change", args=[second.pk]).replace("/change/", "/activate/")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "csrfmiddlewaretoken")
        second.refresh_from_db()
        self.assertFalse(second.is_active)
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertTrue(second.is_active)
        self.assertFalse(first.is_active)

    def test_gmail_access_account(self):
        self._check(GmailAccessAccount, "gmailaccessaccount")

    def test_google_credential_config(self):
        self._check(GoogleCredentialConfig, "googlecredentialconfig")

    def test_aws_credential_config(self):
        self._check(AWSCredentialConfig, "awscredentialconfig")

    def test_get_does_not_run_bedrock_test(self):
        config = AWSCredentialConfig.objects.create(name="Bedrock", is_active=True)
        url = reverse("admin:core_awscredentialconfig_change", args=[config.pk]).replace("/change/", "/test-bedrock/")
        with patch("boto3.client") as client:
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        client.assert_not_called()

    def test_csrf_is_enforced_on_post(self):
        from django.test import Client

        second = GmailAccessAccount.objects.create(name="Second", is_active=False)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(Member.objects.get(email="activate-admin@example.com"))
        url = reverse("admin:core_gmailaccessaccount_change", args=[second.pk]).replace("/change/", "/activate/")
        self.assertEqual(strict.post(url).status_code, 403)
        second.refresh_from_db()
        self.assertFalse(second.is_active)
