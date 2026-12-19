"""Access to the System Intelligence custom admin views.

Every custom URL in ``apps.system_intelligence.admin.usage.urls`` is wrapped with ``admin.site.admin_view``, which lets
in only an Admin (an active staff member). These tests drive the real URLs through the test client to confirm:

* a signed-in regular member is sent to the admin login (302) and never reaches a view, and
* every Admin is allowed, and
* the removed admin chat has no URLs left.
"""

from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.urls import NoReverseMatch, reverse

from apps.core.models import AWSCredentialConfig
from apps.event.tests.helpers import make_admin, make_member
from apps.system_intelligence.models import SystemIntelligenceConfig


class SystemIntelligenceCustomViewGuardTests(TestCase):
    """Drive each admin_view-wrapped custom URL as a regular member and as an Admin."""

    def setUp(self):
        cache.clear()
        # AWS + chat config so any view that loads config does not blow up before
        # the guard would ever be reached on the allowed path.
        AWSCredentialConfig.objects.create(
            name="AWS",
            is_active=True,
            access_key_id="test-key",
            secret_access_key="test-secret",
            default_region="us-west-2",
        )
        SystemIntelligenceConfig.objects.create(
            name="System Intelligence",
            is_active=True,
            model_id="us.anthropic.claude-sonnet-4-20250514-v1:0",
        )
        self.denied_user = make_member(email="regular-member@example.com")
        self.allowed_user = make_admin(email="si-admin@example.com")

    def tearDown(self):
        cache.clear()

    def _urls(self):
        """Map every guarded view name to (url, http_method)."""
        return [
            (reverse("admin:system_intelligence_usage_dashboard"), "get"),
            (reverse("admin:system_intelligence_usage_data"), "get"),
        ]

    def test_a_regular_member_is_sent_to_the_admin_login_on_every_custom_view(self):
        self.client.force_login(self.denied_user)
        for url, method in self._urls():
            with self.subTest(url=url, method=method):
                response = getattr(self.client, method)(url)
                self.assertEqual(response.status_code, 302, f"{method.upper()} {url} should redirect a member")
                self.assertIn(reverse("admin:login"), response["Location"])

    @patch(
        "apps.system_intelligence.admin.usage.dashboard.get_dashboard_context",
        return_value={"cloudwatch": {}},
    )
    def test_every_admin_is_allowed(self, _mock_dashboard_context):
        self.client.force_login(self.allowed_user)
        for url, method in self._urls():
            with self.subTest(url=url, method=method):
                response = getattr(self.client, method)(url)
                self.assertNotIn(
                    response.status_code,
                    (302, 403),
                    f"{method.upper()} {url} should be allowed for an Admin",
                )

    def test_the_admin_chat_urls_are_gone(self):
        for name in (
            "system_intelligence",
            "system_intelligence_new",
            "system_intelligence_send",
            "system_intelligence_action_approve",
            "system_intelligence_export_download",
        ):
            with self.subTest(name=name), self.assertRaises(NoReverseMatch):
                reverse(f"admin:{name}")
        self.client.force_login(self.allowed_user)
        self.assertEqual(self.client.get("/admin/system-intelligence/").status_code, 404)
