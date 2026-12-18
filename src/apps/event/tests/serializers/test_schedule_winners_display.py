"""The public schedule API and the winners: the display settings it always sends, and no winners before the reveal."""

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.event.models import CurrentProjectSchedule
from apps.event.serializers import build_schedule_payload
from apps.event.services.schedule_display import WINNERS_DISPLAY_DEFAULTS
from apps.event.tests.helpers.schedules import GRAND_WINNERS, make_winners_schedule


class ScheduleWinnersDisplayApiTest(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.schedule = make_winners_schedule(show_winners=True)

    def get(self, **headers):
        return self.client.get("/event/schedule/", {"schedule_id": str(self.schedule.pk)}, headers=headers)

    def test_old_rows_send_todays_look(self):
        self.assertEqual(self.schedule.winners_display, {})

        self.assertEqual(self.get().json()["winners_display"], WINNERS_DISPLAY_DEFAULTS)

    def test_settings_are_sent_complete_and_normalized(self):
        CurrentProjectSchedule.objects.filter(pk=self.schedule.pk).update(
            winners_display={"version": 1, "grand": {"style": "card", "logos": True}, "heading": 7, "junk": 1}
        )

        display = self.get().json()["winners_display"]

        self.assertEqual(display, {**WINNERS_DISPLAY_DEFAULTS, "grand": {"show": True, "style": "card"}})

    def test_changing_the_settings_changes_the_etag(self):
        first = self.get()
        self.schedule.winners_display = {"version": 1, "grand": {"style": "large"}}
        self.schedule.save()

        second = self.get(if_none_match=first["ETag"])

        self.assertEqual(second.status_code, 200)
        self.assertNotEqual(second["ETag"], first["ETag"])
        self.assertEqual(second.json()["winners_display"]["grand"]["style"], "large")


class WinnersStayPrivateUntilTheRevealTest(TestCase):
    """Phase 1b: while Show winners is off, the public payload carries no winner at all (the admin preview still does)."""

    def setUp(self):
        cache.clear()

    def payload(self, show_winners):
        return build_schedule_payload(make_winners_schedule(name=f"Shown {show_winners}", show_winners=show_winners))

    def test_hidden_winners_are_left_out_of_the_payload(self):
        payload = self.payload(show_winners=False)

        self.assertIs(payload["show_winners"], False)
        self.assertEqual(payload["grand_winners"], [])
        tracks = [track for section in payload["sections"] for track in section["tracks"]]
        self.assertEqual({track["winner"] for track in tracks}, {""})
        self.assertNotIn("Power Aspire", str(payload))
        self.assertNotIn("CADalysts", str(payload))

    def test_shown_winners_are_all_sent(self):
        payload = self.payload(show_winners=True)

        self.assertEqual(payload["grand_winners"], GRAND_WINNERS)
        winners = [track["winner"] for section in payload["sections"] for track in section["tracks"] if track["winner"]]
        self.assertEqual(winners, ["CAP-203: Power Aspire"])

    def test_the_payload_keeps_its_shape_while_hidden(self):
        hidden, shown = self.payload(show_winners=False), self.payload(show_winners=True)

        self.assertEqual(set(hidden), set(shown))
        self.assertEqual(set(hidden["sections"][0]["tracks"][0]), set(shown["sections"][0]["tracks"][0]))
