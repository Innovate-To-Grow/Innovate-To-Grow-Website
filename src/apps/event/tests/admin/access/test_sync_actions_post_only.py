"""The schedule's "Sync from Google Sheets" row and detail actions sync on POST only.

Unfold routes its actions for any method, so a link, a prefetch or a cross-site GET carrying the admin's cookie used
to rewrite the schedule from the sheet. A GET now only shows a confirmation whose form POSTs back with the CSRF token.
"""

from unittest.mock import patch

from django.urls import reverse

from apps.event.models import CurrentProjectSchedule
from apps.event.tests.admin.current_projects.test_current_project_admin import _CurrentProjectScheduleAdminCase

SYNC = "apps.event.admin.schedule.sheet_pull.sync_schedule"
ACTIONS = (
    "admin:event_currentprojectschedule_sync_from_google_sheets",
    "admin:event_currentprojectschedule_sync_from_google_sheets_detail",
)


class SyncActionsPostOnlyTests(_CurrentProjectScheduleAdminCase):
    def setUp(self):
        super().setUp()
        self.schedule = CurrentProjectSchedule.objects.create(name="Spring Showcase", is_active=False)

    @patch(SYNC)
    def test_get_shows_a_confirmation_and_does_not_sync(self, mock_sync):
        for name in ACTIONS:
            with self.subTest(name):
                url = reverse(name, args=[self.schedule.pk])
                response = self.client.get(url)

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'method="post"')
                self.assertContains(response, "csrfmiddlewaretoken")
        mock_sync.assert_not_called()

    @patch(SYNC)
    def test_post_runs_the_sync(self, mock_sync):
        for name in ACTIONS:
            with self.subTest(name):
                mock_sync.reset_mock()
                self.client.post(reverse(name, args=[self.schedule.pk]))
                mock_sync.assert_called_once_with(self.schedule, sync_type="manual")
