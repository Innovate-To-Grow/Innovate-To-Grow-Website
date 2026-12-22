"""s15-02: the event form says so when a service configuration does not exist."""

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.core.models import AWSCredentialConfig, EmailServiceConfig, GoogleCredentialConfig
from apps.event.tests.helpers import make_superuser


class EventFormMissingConfigsTests(TestCase):
    def setUp(self):
        cache.clear()
        make_superuser()
        self.client.login(username="admin@example.com", password="testpass123")

    def test_add_page_reports_missing_configurations(self):
        EmailServiceConfig.objects.all().delete()
        GoogleCredentialConfig.objects.all().delete()
        AWSCredentialConfig.objects.all().delete()

        response = self.client.get(reverse("admin:event_event_add"))

        self.assertContains(response, "No email service configuration found")
        self.assertContains(response, "No Google account configuration found")
        self.assertContains(response, "No AWS credential configuration found")
