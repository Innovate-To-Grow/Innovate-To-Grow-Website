"""Saving the Winners display page: three columns only, a readable admin log entry, and the way back to the page.
Typed confirmations are on, as in production: a Save that turns Show winners on carries its phrase (the confirmation
itself: test_winners_display_reveal)."""

import re

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.messages import get_messages
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext

from apps.event.models import CurrentProjectSchedule
from apps.event.tests.admin.winners_display.cases import WinnersDisplayCase


@override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
class WinnersDisplaySaveTest(WinnersDisplayCase):
    def save(self, **overrides):
        return self.client.post(self.page_url, self.form_data(action="save", **overrides))

    @override_settings(REQUEST_RATE_LIMITS_ENABLED=False)
    def test_save_writes_only_the_three_columns(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.save(show_winners="on", grand_style="card", reveal_confirm="show winners")

        self.assertRedirects(response, self.page_url, fetch_redirect_response=False)
        updates = [q["sql"] for q in queries if q["sql"].lstrip().upper().startswith("UPDATE")]
        # (An active schedule's save also runs the model's "only one active schedule" update on the other rows.)
        own = [sql for sql in updates if '"winners_display"' in sql]
        self.assertEqual(len(own), 1, updates)
        assigned = own[0].split(" SET ", 1)[1].split(" WHERE ", 1)[0]
        self.assertEqual(set(re.findall(r'"(\w+)" = ', assigned)), {"show_winners", "winners_display", "updated_at"})
        self.assertFalse([sql for sql in updates if '"grand_winners"' in sql])
        schedule = self.reload()
        self.assertIs(schedule.show_winners, True)
        self.assertEqual(schedule.winners_display, {"version": 1, "grand": {"style": "card"}})

    def test_save_logs_a_readable_list_of_changes(self):
        self.save(
            show_winners="on",
            grand_style="card",
            award_label_CAP="TriCal Engineering Award",
            reveal_confirm="show winners",
        )

        entry = LogEntry.objects.get()
        self.assertEqual(entry.action_flag, CHANGE)
        self.assertEqual(entry.object_id, str(self.schedule.pk))
        self.assertEqual(
            entry.change_message,
            "Winners display: Show winners: off → on; Grand-award style: line → card; "
            "CAP label: '' → 'TriCal Engineering Award'",
        )

    def test_save_says_when_visitors_see_it(self):
        response = self.save(heading="Champions")

        messages = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertEqual(len(messages), 1)
        self.assertIn("Saved. Visitors see the change within about 1–6 minutes", messages[0])
        self.assertIn("View the schedule ↗", messages[0])
        self.assertEqual(self.reload().winners_display, {"version": 1, "heading": "Champions"})

    def test_saving_the_same_settings_writes_nothing(self):
        before = self.reload().updated_at

        response = self.save()

        self.assertRedirects(response, self.page_url, fetch_redirect_response=False)
        self.assertFalse(LogEntry.objects.exists())
        self.assertEqual(self.reload().updated_at, before)
        messages = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertEqual(messages, ["Nothing changed, so nothing was saved."])

    def test_reset_to_defaults_saves_an_empty_object(self):
        CurrentProjectSchedule.objects.filter(pk=self.schedule.pk).update(
            winners_display={"version": 1, "grand": {"style": "card"}, "award_labels": {"CAP": "X"}}
        )

        self.save()

        self.assertEqual(self.reload().winners_display, {})

    def test_invalid_settings_show_the_page_again_and_save_nothing(self):
        response = self.save(heading="H" * 61, show_winners="on")

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Review the highlighted settings. Nothing was saved.", status_code=400)
        self.assertContains(response, "data-form-bound", status_code=400)
        self.assertContains(response, "Ensure this value has at most 60 characters", status_code=400)
        self.assertIs(self.reload().show_winners, False)
        self.assertFalse(LogEntry.objects.exists())

    def test_a_post_without_the_save_action_saves_nothing(self):
        response = self.client.post(self.page_url, self.form_data(show_winners="on"))

        self.assertEqual(response.status_code, 400)
        self.assertIs(self.reload().show_winners, False)
