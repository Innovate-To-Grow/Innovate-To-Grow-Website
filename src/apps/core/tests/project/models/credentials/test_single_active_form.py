"""A form may activate a second single-active config: save() swaps the active row."""

from django import forms
from django.test import TestCase

from apps.core.models import (
    AWSCredentialConfig,
    EmailServiceConfig,
    GmailAccessAccount,
    GoogleCredentialConfig,
    SendVerificationConfig,
)


class SingleActiveFormTests(TestCase):
    def _check(self, model):
        old = model.objects.create(name="Old", is_active=True)
        form_class = forms.modelform_factory(model, fields=["name", "is_active"])
        form = form_class({"name": "New", "is_active": "on"})
        self.assertTrue(form.is_valid(), form.errors)
        new = form.save()
        old.refresh_from_db()
        self.assertTrue(new.is_active)
        self.assertFalse(old.is_active)
        self.assertEqual(list(model.objects.filter(is_active=True)), [new])

    def test_send_verification_config(self):
        self._check(SendVerificationConfig)

    def test_google_credential_config(self):
        self._check(GoogleCredentialConfig)

    def test_gmail_access_account(self):
        self._check(GmailAccessAccount)

    def test_aws_credential_config(self):
        self._check(AWSCredentialConfig)

    def test_email_service_config(self):
        self._check(EmailServiceConfig)
