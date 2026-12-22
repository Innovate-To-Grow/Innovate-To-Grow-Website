"""The account-deletion code goes only to a verified address (audit s02b-04)."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APITestCase

from apps.authn.models import ContactEmail

Member = get_user_model()


class DeleteAccountVerifiedEmailTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.member = Member.objects.create_user(password="StrongPass123!", is_active=True)
        self.client.force_authenticate(user=self.member)

    @patch("apps.authn.serializers.email_code.account_deletion.issue_email_challenge")
    def test_code_goes_to_the_verified_secondary_not_the_unverified_primary(self, issue):
        ContactEmail.objects.create(
            member=self.member, email_address="typo@example.org", email_type="primary", verified=False
        )
        ContactEmail.objects.create(
            member=self.member, email_address="real@example.org", email_type="secondary", verified=True
        )
        response = self.client.post("/authn/delete-account/request-code/", {}, format="json")
        self.assertEqual(response.status_code, 202, response.data)
        self.assertEqual(issue.call_args.kwargs["target_email"], "real@example.org")

    @patch("apps.authn.serializers.email_code.account_deletion.issue_email_challenge")
    def test_no_verified_email_is_refused(self, issue):
        ContactEmail.objects.create(
            member=self.member, email_address="typo@example.org", email_type="primary", verified=False
        )
        response = self.client.post("/authn/delete-account/request-code/", {}, format="json")
        self.assertEqual(response.status_code, 400)
        issue.assert_not_called()
