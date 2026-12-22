"""s15-03: the schedule Pull endpoint syncs on POST only."""

from unittest.mock import patch

from django.urls import reverse

from apps.event.tests.admin.current_projects.test_current_project_admin import _CurrentProjectScheduleAdminCase


class PullViewPostOnlyTests(_CurrentProjectScheduleAdminCase):
    @patch("apps.event.admin.schedule.sheet_pull.sync_schedule")
    def test_get_is_refused_without_syncing(self, mock_sync):
        response = self.client.get(reverse("admin:event_currentprojectschedule_pull"))

        self.assertEqual(response.status_code, 405)
        mock_sync.assert_not_called()
