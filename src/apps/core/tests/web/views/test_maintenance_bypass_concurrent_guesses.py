"""Bypass guesses in flight together count against the failure limit before their password hash runs.

The view read the failure count, ran the slow PBKDF2 check, and counted the failure only afterwards, so a burst of
concurrent wrong guesses all passed the lockout check before any of them was counted: each process accepted about
its share plus the burst size per window instead of its share. Here each guess's hash is still running when the next
guess arrives (a re-entrant check), which is that burst without threads.
"""

from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIRequestFactory

from apps.core.models import SiteMaintenanceControl
from apps.core.tests.request_limits.helpers import isolate, view_limit
from apps.core.views.maintenance import BYPASS_FAILURES, MaintenanceBypassView

URL = "/maintenance/bypass/"
BURST = 8
LIMIT = 3


@view_limit(**{BYPASS_FAILURES: (LIMIT, 60)})
class ConcurrentBypassGuessTests(TestCase):
    def setUp(self):
        cache.clear()
        isolate(self)
        SiteMaintenanceControl.objects.create(pk=1, is_maintenance=True, bypass_password="secret123")
        self.checked, self.statuses = [], []
        self.real_check = SiteMaintenanceControl.check_bypass_password

    def guess(self, password="guess"):
        request = APIRequestFactory().post(URL, {"password": password}, format="json")
        response = MaintenanceBypassView.as_view()(request)
        self.statuses.append(response.status_code)
        return response

    def overlapping_check(self, config, password):
        """The hash of this guess is still running when the next guess of the burst arrives."""
        self.checked.append(password)
        if len(self.checked) + self.statuses.count(429) < BURST:
            self.guess()
        return self.real_check(config, password)

    def test_a_burst_of_wrong_guesses_gets_only_the_limit_checked(self):
        with patch.object(
            SiteMaintenanceControl, "check_bypass_password", autospec=True, side_effect=self.overlapping_check
        ):
            self.guess()

        self.assertEqual(len(self.checked), LIMIT)
        self.assertEqual(sorted(self.statuses), [403] * LIMIT + [429])

    def test_a_correct_password_in_flight_does_not_use_up_a_failure(self):
        for _ in range(LIMIT + 2):
            self.assertEqual(self.guess("secret123").status_code, 200)

        self.assertEqual([self.guess().status_code for _ in range(LIMIT + 1)], [403] * LIMIT + [429])
