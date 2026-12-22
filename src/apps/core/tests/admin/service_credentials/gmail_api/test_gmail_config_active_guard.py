"""The Gmail API config form refuses changes that would stop the email sent through it."""

import uuid

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.authn.models import Member
from apps.core.models import EmailServiceConfig, GmailApiProviderConfig, GmailApiSubject


def _config(name, *, active):
    now = timezone.now()
    config = GmailApiProviderConfig(
        name=name,
        is_active=active,
        key_secret_ref="arn:aws:secretsmanager:us-west-2:123456789012:secret:example",
        key_version_id=str(uuid.uuid4()),
        service_account_email="sender-svc@example-project.iam.gserviceaccount.com",
        project_id="example-project",
        client_id="123456789",
        key_id="a" * 40,
        key_installed_at=now,
        access_checked_at=now,
    )
    config.save()
    subject = GmailApiSubject.objects.create(config=config, subject="i2g@example.org", verified_at=now)
    return config, subject


class GmailConfigActiveGuardTests(TestCase):
    def setUp(self):
        cache.clear()
        admin = Member.objects.create_user(email="gmail-guard@example.com", password="x-Password-123")
        admin.is_staff = True
        admin.save()
        self.client.force_login(admin)
        EmailServiceConfig(name="Main", is_active=True, provider="gmail", from_email="i2g@example.org").save()

    def _post(self, config, subject, *, active, keep_subject=True):
        data = {
            "name": config.name,
            "max_recipients_per_message": str(config.max_recipients_per_message),
            "max_message_bytes": str(config.max_message_bytes),
            "credential_mail": config.credential_mail,
            "subjects-TOTAL_FORMS": "1",
            "subjects-INITIAL_FORMS": "1",
            "subjects-MIN_NUM_FORMS": "0",
            "subjects-MAX_NUM_FORMS": "1000",
            "subjects-0-id": str(subject.pk),
            "subjects-0-config": str(config.pk),
            "subjects-0-subject": subject.subject,
            "_save": "Save",
        }
        if active:
            data["is_active"] = "on"
        if not keep_subject:
            data["subjects-0-DELETE"] = "on"
        return self.client.post(reverse("admin:core_gmailapiproviderconfig_change", args=[config.pk]), data)

    def test_deactivating_the_sending_config_is_refused(self):
        config, subject = _config("Sending", active=True)
        response = self._post(config, subject, active=False)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "would stop all email")
        config.refresh_from_db()
        self.assertTrue(config.is_active)

    def test_standby_can_stay_inactive(self):
        _config("Sending", active=True)
        standby, subject = _config("Standby", active=False)
        self.assertEqual(self._post(standby, subject, active=False).status_code, 302)

    def test_activating_standby_without_from_address_is_refused(self):
        _config("Sending", active=True)
        standby, subject = _config("Standby", active=False)
        response = self._post(standby, subject, active=True, keep_subject=False)
        self.assertEqual(response.status_code, 200)
        standby.refresh_from_db()
        self.assertFalse(standby.is_active)
