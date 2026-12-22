"""The site dashboard and its authenticated, aggregate-only refresh feed."""

from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.event.tests.helpers import make_superuser
from apps.system_intelligence.models import DailyAIUsage


class UsageDashboardViewTest(TestCase):
    def setUp(self):
        self.client.force_login(make_superuser(email="usageadmin@example.com"))
        cache.clear()
        self.addCleanup(cache.clear)
        self.row = DailyAIUsage.objects.create(
            feature=DailyAIUsage.Feature.MAIL,
            day=timezone.localdate(timezone=timezone.get_default_timezone()),
            model_id="deepseek-chat",
            provider_name="Team Gateway",
            invocations=4,
            input_tokens=123,
            output_tokens=20,
        )

    def test_page_renders_for_staff(self):
        with patch("boto3.client") as client:
            response = self.client.get(reverse("admin:system_intelligence_usage_dashboard"))
        client.assert_not_called()
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "admin/system_intelligence/usage_dashboard.html")
        self.assertContains(response, "Site AI Usage")
        self.assertContains(response, "Team Gateway")
        self.assertContains(response, "By Provider and Model")
        self.assertContains(response, "By Feature")
        self.assertNotContains(response, "CloudWatch")
        self.assertContains(response, "si-usage-refresh")
        self.assertContains(response, 'id="tabs-items"')
        self.assertContains(response, 'href="/admin/system_intelligence/systemintelligenceconfig/"')
        self.assertContains(response, 'href="/admin/system-intelligence/usage/" class="active"')
        self.assertContains(response, 'href="/admin/system_intelligence/assistantconversationlog/"')
        self.assertNotContains(response, "si-usage-fullscreen")

    def test_page_uses_theme_aware_dashboard_assets(self):
        response = self.client.get(reverse("admin:system_intelligence_usage_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "system_intelligence/css/usage-dashboard.css?v=20261220-site-usage")
        self.assertContains(response, "Completed model calls across all providers")
        self.assertContains(response, "si-usage-title")
        self.assertContains(response, "si-usage-hero-row")
        self.assertContains(response, "si-usage-hero-copy")
        self.assertContains(response, "si-usage-scroll-panel")
        self.assertContains(response, "si-usage-scroll-body")
        self.assertContains(response, "lg:col-span-2")
        self.assertContains(response, 'data-stat-label="input_tokens"')
        self.assertContains(response, 'data-stat-detail="input_tokens"')
        self.assertContains(response, "Input Tokens (30d)")
        self.assertContains(response, "Output Tokens (30d)")
        self.assertContains(response, "Invocations (30d)")
        self.assertContains(response, "All providers")
        self.assertContains(response, "renderFallbackBars")
        self.assertContains(response, "si-usage-fallback-chart")
        self.assertContains(response, "preferSvgCharts")
        self.assertContains(response, "function palette()")
        self.assertContains(response, "new MutationObserver")
        self.assertNotContains(response, "Tokens by Source (30d)")
        self.assertNotContains(response, "Recent Conversations")
        self.assertNotContains(response, "Top Prompts (30d)")
        self.assertNotContains(response, "Cache Read (24h)")
        self.assertNotContains(response, "Cache Write (24h)")
        self.assertNotContains(response, "Cache Hit Rate")
        self.assertNotContains(response, "Conversations Today")
        self.assertNotContains(response, "Messages (7d)")
        self.assertNotContains(response, "si-usage-local")
        self.assertNotContains(response, "Application audit logs")
        self.assertNotContains(response, "From local audit logs")
        self.assertNotContains(response, "Logged assistant turns")
        self.assertNotContains(response, "preferLocal")
        self.assertNotContains(response, "hasPositiveMetric")
        self.assertNotContains(response, "cdn.jsdelivr.net/npm/chart.js")
        self.assertNotContains(response, "cdn.jsdelivr.net/npm/chartjs-plugin-datalabels")
        self.assertNotContains(response, "rgba(255,255,255,0.6)")
        self.assertNotContains(response, "rgba(0,0,0,0.5)")

    def test_page_redirects_anonymous_to_login(self):
        self.client.logout()
        url = reverse("admin:system_intelligence_usage_dashboard")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

    def test_data_endpoint_returns_json_with_expected_keys(self):
        response = self.client.get(reverse("admin:system_intelligence_usage_data"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")
        payload = response.json()
        self.assertEqual(set(payload), {"usage"})
        usage = payload["usage"]
        self.assertTrue(usage["available"])
        self.assertEqual(usage["totals"], {"input_tokens": 123, "output_tokens": 20, "invocations": 4})
        self.assertEqual(usage["by_feature"][0]["feature"], "Inbox Scam Review")

    def test_data_endpoint_force_bypasses_cache(self):
        url = reverse("admin:system_intelligence_usage_data")
        self.client.get(url)
        self.row.delete()
        self.assertEqual(self.client.get(url).json()["usage"]["totals"]["invocations"], 4)
        response = self.client.get(url, {"force": "1"})
        self.assertEqual(response.json()["usage"]["totals"]["invocations"], 0)

    def test_data_endpoint_redirects_anonymous(self):
        self.client.logout()
        response = self.client.get(reverse("admin:system_intelligence_usage_data"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])
