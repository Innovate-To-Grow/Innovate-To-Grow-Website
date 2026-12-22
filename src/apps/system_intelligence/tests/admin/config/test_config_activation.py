import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.contrib.messages import get_messages
from django.db import IntegrityError, connections
from django.test import Client, TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse

from apps.event.tests.helpers import make_member, make_superuser
from apps.system_intelligence.models import SystemIntelligenceConfig


class ConfigActivationTests(TestCase):
    def setUp(self):
        self.admin_user = make_superuser()

    def test_activate_this_config_marks_active_and_redirects(self):
        config = SystemIntelligenceConfig.objects.create(name="ToActivate", is_active=False)
        url = reverse("admin:system_intelligence_systemintelligenceconfig_activate_this_config", args=[config.pk])
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin_user)
        self.assertContains(client.get(url), "Activate ToActivate")
        self.assertFalse(SystemIntelligenceConfig.objects.get(pk=config.pk).is_active)
        self.assertEqual(client.post(url).status_code, 403)
        response = client.post(url, {"csrfmiddlewaretoken": client.cookies["csrftoken"].value})
        config.refresh_from_db()
        self.assertTrue(config.is_active)
        self.assertEqual(response.status_code, 302)
        self.assertIn(str(config.pk), response.url)

    def test_activation_requires_an_admin(self):
        config = SystemIntelligenceConfig.objects.create(name="Restricted", is_active=False)
        url = reverse("admin:system_intelligence_systemintelligenceconfig_activate_this_config", args=[config.pk])
        self.client.force_login(make_member(email="member@example.com"))
        for response in (self.client.get(url), self.client.post(url)):
            self.assertEqual(response.status_code, 302)
            self.assertIn("/admin/login/", response["Location"])
        config.refresh_from_db()
        self.assertFalse(config.is_active)

    def test_activation_rejects_other_methods_and_unknown_configs(self):
        config = SystemIntelligenceConfig.objects.create(name="Other", is_active=False)
        url = reverse("admin:system_intelligence_systemintelligenceconfig_activate_this_config", args=[config.pk])
        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.put(url).status_code, 405)
        self.assertEqual(self.client.get(url.replace(str(config.pk), str(uuid.uuid4()))).status_code, 404)

    def test_activation_race_reports_an_error(self):
        config = SystemIntelligenceConfig.objects.create(name="Racing", is_active=False)
        url = reverse("admin:system_intelligence_systemintelligenceconfig_activate_this_config", args=[config.pk])
        self.client.force_login(self.admin_user)
        with patch.object(SystemIntelligenceConfig, "save", side_effect=IntegrityError("race")):
            response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            [str(m) for m in get_messages(response.wsgi_request)],
            ["Another configuration was activated at the same time. Try again."],
        )


class ConfigActivationConcurrencyTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_activation_preserves_one_active_configuration(self):
        user = make_superuser()
        configs = [SystemIntelligenceConfig.objects.create(name=name, is_active=False) for name in ("First", "Second")]
        barrier = Barrier(len(configs), timeout=10)

        def activate(config):
            try:
                client = Client()
                client.force_login(user)
                url = reverse(
                    "admin:system_intelligence_systemintelligenceconfig_activate_this_config", args=[config.pk]
                )
                barrier.wait()
                return client.post(url).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=len(configs)) as workers:
            self.assertEqual(list(workers.map(activate, configs)), [302, 302])
        self.assertEqual(SystemIntelligenceConfig.objects.filter(is_active=True).count(), 1)
