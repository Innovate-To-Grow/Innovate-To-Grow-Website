"""'Pull Project Resources' syncs only on the page's CSRF-checked POST, never on a GET (s17-10)."""

from unittest.mock import patch

from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse

from apps.event.tests.helpers import make_superuser
from apps.projects.models import PastProjectsSheetConfig
from apps.projects.services.sheet_sync import PastProjectSyncStats

SYNC = "apps.projects.admin.past_projects_sheet_config.sync_past_projects"
PULL = reverse("admin:projects_pastprojectssheetconfig_pull")
CHANGELIST = reverse("admin:projects_pastprojectssheetconfig_changelist")


class PullMethodTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_superuser(email="puller@example.com")
        self.client.force_login(self.admin)
        PastProjectsSheetConfig.objects.create(name="Prod", is_active=True)

    def test_get_never_syncs(self):
        with patch(SYNC) as sync:
            response = self.client.get(PULL)
        self.assertRedirects(response, CHANGELIST, fetch_redirect_response=False)
        sync.assert_not_called()

    def test_post_syncs(self):
        with patch(SYNC, return_value=PastProjectSyncStats(rows_read=1)) as sync:
            response = self.client.post(PULL)
        self.assertRedirects(response, CHANGELIST, fetch_redirect_response=False)
        sync.assert_called_once()

    def test_post_without_the_csrf_token_is_refused(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        with patch(SYNC) as sync:
            response = client.post(PULL)
        self.assertEqual(response.status_code, 403)
        sync.assert_not_called()
