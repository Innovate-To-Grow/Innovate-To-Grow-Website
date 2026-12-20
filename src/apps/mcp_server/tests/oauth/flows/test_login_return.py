"""The custom admin login must bring the Admin back to the consent page it was sent from."""

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.authn.models import ContactEmail
from apps.mcp_server.tests.helpers import make_admin
from apps.mcp_server.tests.oauth.support import make_request

PASSWORD = "pw-Admin-123!"


class LoginReturnTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        admin = make_admin()
        ContactEmail.objects.get_or_create(
            member=admin, email_address="admin@example.com", defaults={"email_type": "primary", "verified": True}
        )
        self.consent_url = reverse("mcp_server:consent", args=[make_request().pk])

    def test_password_login_returns_to_consent(self):
        login_url = self.client.get(self.consent_url)["Location"]
        response = self.client.post(login_url, {"mode": "password", "email": "admin@example.com", "password": PASSWORD})
        self.assertRedirects(response, self.consent_url, fetch_redirect_response=False)
        self.assertEqual(self.client.get(self.consent_url).status_code, 200)
