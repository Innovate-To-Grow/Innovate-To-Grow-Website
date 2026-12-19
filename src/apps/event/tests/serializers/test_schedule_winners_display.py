"""The public schedule API and the winners: the display settings it always sends, and no winners before the reveal."""

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.event.models import CurrentProjectSchedule, EventScheduleTrack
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

    def test_text_sizes_are_sent_for_every_part_with_a_bad_size_as_default(self):
        sizes = {"heading": "large", "grand_label": "tiny", "grand_winner": 2, "track": "extra_large"}
        CurrentProjectSchedule.objects.filter(pk=self.schedule.pk).update(winners_display={"sizes": sizes})

        sent = self.get().json()["winners_display"]["sizes"]

        self.assertEqual(
            sent, {"heading": "large", "grand_label": "default", "grand_winner": "default", "track": "extra_large"}
        )

    def test_changing_the_settings_changes_the_etag(self):
        first = self.get()
        self.schedule.winners_display = {"version": 1, "grand": {"style": "large"}}
        self.schedule.save()

        second = self.get(if_none_match=first["ETag"])

        self.assertEqual(second.status_code, 200)
        self.assertNotEqual(second["ETag"], first["ETag"])
        self.assertEqual(second.json()["winners_display"]["grand"]["style"], "large")

    def test_custom_html_is_sent_sanitized_switched_on_and_not_blank(self):
        unsafe = '<p onclick="steal()">Thanks <script>x()</script></p>'
        blocks = [
            {"id": "thanks", "position": "after_heading", "html": unsafe},
            {"id": "off", "position": "end_of_section", "html": "<p>Not yet</p>", "enabled": False},
            {"id": "blank", "position": "end_of_section", "html": "<!-- a note only -->"},
            {"id": "elsewhere", "position": "sidebar", "html": "<p>Unknown position</p>"},
        ]
        CurrentProjectSchedule.objects.filter(pk=self.schedule.pk).update(winners_display={"custom_html": blocks})

        sent = self.get().json()["winners_display"]["custom_html"]

        placed = [(block["id"], block["position"], block["enabled"]) for block in sent]
        self.assertEqual(placed, [("thanks", "after_heading", True)])
        self.assertTrue(sent[0]["html"].startswith("<p>Thanks "))
        for gone in ("<script", "onclick", "steal", "Not yet", "Unknown position"):
            self.assertNotIn(gone, str(sent))


class WinnersStayPrivateUntilTheRevealTest(TestCase):
    """Phase 1b: while Show winners is off, the public payload carries no winner and no custom HTML at all (the admin
    preview still does). The custom HTML also waits until the section has winners to show, as visitors see it."""

    def setUp(self):
        cache.clear()

    def payload(self, show_winners):
        display = {"custom_html": [{"id": "thanks", "position": "end_of_section", "html": "<p>Congratulations</p>"}]}
        return build_schedule_payload(
            make_winners_schedule(name=f"Shown {show_winners}", show_winners=show_winners, winners_display=display)
        )

    def test_hidden_winners_are_left_out_of_the_payload(self):
        payload = self.payload(show_winners=False)

        self.assertIs(payload["show_winners"], False)
        self.assertEqual(payload["grand_winners"], [])
        tracks = [track for section in payload["sections"] for track in section["tracks"]]
        self.assertEqual({track["winner"] for track in tracks}, {""})
        self.assertNotIn("Power Aspire", str(payload))
        self.assertNotIn("CADalysts", str(payload))

    def test_custom_html_is_left_out_too_while_hidden(self):
        payload = self.payload(show_winners=False)

        self.assertEqual(payload["winners_display"]["custom_html"], [])
        self.assertNotIn("Congratulations", str(payload))

    def test_custom_html_also_waits_until_the_section_has_winners_to_show(self):
        def schedule(name, grand_winners=GRAND_WINNERS, **settings):
            thanks = {"id": "thanks", "position": "end_of_section", "html": "<p>Bravo</p>"}
            display = {**settings, "custom_html": [thanks]}
            return make_winners_schedule(
                name=name, show_winners=True, grand_winners=grand_winners, winners_display=display
            )

        unsynced = schedule("Unsynced", grand_winners=[])
        EventScheduleTrack.objects.filter(section__config=unsynced).update(winner="")
        cases = [
            (unsynced, []),
            (schedule("Both parts hidden", grand={"show": False}, tracks={"show": False}), []),
            (schedule("Track winners shown", grand={"show": False}), ["<p>Bravo</p>"]),
        ]
        for config, sent in cases:
            with self.subTest(config.name):
                custom_html = build_schedule_payload(config)["winners_display"]["custom_html"]
                self.assertEqual([block["html"] for block in custom_html], sent)

    def test_shown_winners_are_all_sent(self):
        payload = self.payload(show_winners=True)

        self.assertEqual(payload["grand_winners"], GRAND_WINNERS)
        winners = [track["winner"] for section in payload["sections"] for track in section["tracks"] if track["winner"]]
        self.assertEqual(winners, ["CAP-203: Power Aspire"])
        sent = payload["winners_display"]["custom_html"]
        self.assertEqual([block["html"] for block in sent], ["<p>Congratulations</p>"])

    def test_the_payload_keeps_its_shape_while_hidden(self):
        hidden, shown = self.payload(show_winners=False), self.payload(show_winners=True)

        self.assertEqual(set(hidden), set(shown))
        self.assertEqual(set(hidden["sections"][0]["tracks"][0]), set(shown["sections"][0]["tracks"][0]))
