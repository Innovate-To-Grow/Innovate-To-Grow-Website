"""The live preview's payload (a schedule's winners and its settings, read from the database) and its notes."""

import datetime

from django.test import TestCase
from django.utils import timezone

from apps.event.models import CurrentProjectSchedule, EventScheduleTrack
from apps.event.services.schedule_display import preview_notes, winners_preview_payload
from apps.event.tests.helpers.schedules import GRAND_WINNERS as GRAND
from apps.event.tests.helpers.schedules import make_winners_schedule as make_schedule


def texts(notes, level=None):
    return [note["text"] for note in notes if level is None or note["level"] == level]


class WinnersPreviewPayloadTest(TestCase):
    def test_payload_is_the_winners_part_of_the_schedule_with_complete_settings(self):
        schedule = make_schedule(show_winners=True, winners_display={"version": 1, "grand": {"style": "card"}})

        payload = winners_preview_payload(schedule)

        self.assertEqual(payload["event"], {"id": str(schedule.pk), "name": "2026 Fall I2G Event"})
        self.assertIs(payload["show_winners"], True)
        self.assertEqual(payload["grand_winners"], GRAND)
        self.assertEqual([section["code"] for section in payload["sections"]], ["CAP", "CSE"])
        track = payload["sections"][0]["tracks"][0]
        self.assertEqual(
            {key: track[key] for key in ("track_number", "topic", "room", "winner")},
            {"track_number": 1, "topic": "Mechanics", "room": "GLCR 165", "winner": "CAP-203: Power Aspire"},
        )
        self.assertNotIn("slots", track)
        self.assertEqual(payload["winners_display"]["grand"], {"show": True, "style": "card"})
        self.assertEqual(payload["winners_display"]["heading"], "Winners!")

    def test_winners_are_included_while_show_winners_is_off(self):
        payload = winners_preview_payload(make_schedule(show_winners=False))

        self.assertEqual(payload["grand_winners"], GRAND)
        self.assertEqual(payload["sections"][0]["tracks"][0]["winner"], "CAP-203: Power Aspire")

    def test_grand_winner_rows_that_are_not_objects_are_left_out(self):
        payload = winners_preview_payload(make_schedule(grand_winners=[GRAND[0], "junk", 3]))

        self.assertEqual(payload["grand_winners"], [GRAND[0]])

    def test_custom_html_comes_sanitized_at_its_positions_even_while_show_winners_is_off(self):
        blocks = [
            {"id": "a", "position": "after_heading", "html": '<p onclick="x()">Thanks</p><script>x()</script>'},
            {"id": "b", "position": "end_of_section", "html": "<p>Off</p>", "enabled": False},
            {"id": "c", "position": "before_heading", "html": "<p>Hello</p>"},
        ]
        schedule = make_schedule(show_winners=False, winners_display={"custom_html": blocks})

        published = winners_preview_payload(schedule)["winners_display"]["custom_html"]

        placed = [(item["id"], item["position"]) for item in published]
        self.assertEqual(placed, [("a", "after_heading"), ("c", "before_heading")])
        self.assertTrue(published[0]["html"].startswith("<p>Thanks</p>"))
        self.assertNotIn("<script", published[0]["html"])
        self.assertNotIn("onclick", published[0]["html"])


class PreviewNotesTest(TestCase):
    def test_label_sources_and_last_sync(self):
        synced = timezone.make_aware(datetime.datetime(2026, 12, 18, 16, 52))
        schedule = make_schedule(
            show_winners=True, last_synced_at=synced, winners_display={"award_labels": {"CSE": "Software Prize"}}
        )

        notes = preview_notes(schedule, winners_preview_payload(schedule))
        local = timezone.localtime(synced)

        self.assertEqual(
            texts(notes, "info"),
            [
                "CAP label: from the sheet (TriCal Engineering Award).",
                "CSE label: typed here (Software Prize).",
                f"Winners last synced {local.day} {local:%b %Y, %H:%M}.",
            ],
        )
        self.assertEqual(texts(notes, "warning"), [])

    def test_warnings_say_why_visitors_see_no_section(self):
        hidden = make_schedule(show_winners=False)
        self.assertIn(
            "Show winners is off: visitors see no winners section.",
            texts(preview_notes(hidden, winners_preview_payload(hidden)), "warning"),
        )

        CurrentProjectSchedule.objects.all().delete()
        empty = make_schedule(show_winners=True, grand_winners=[])
        EventScheduleTrack.objects.update(winner="")
        notes = preview_notes(empty, winners_preview_payload(empty))
        self.assertEqual(texts(notes, "warning"), ["No winners synced yet: add them to the sheet, then pull it."])
        self.assertIn("This schedule has not been synced from its sheet yet.", texts(notes, "info"))

    def test_settings_that_hide_both_parts_are_noted(self):
        schedule = make_schedule(
            show_winners=True, winners_display={"grand": {"show": False}, "tracks": {"show": False}}
        )

        notes = preview_notes(schedule, winners_preview_payload(schedule))

        self.assertEqual(texts(notes, "warning"), ["With these settings the section has no winners to show."])

    def test_custom_html_notes_say_what_is_left_out_and_that_it_needs_winners(self):
        blocks = [
            {"id": "a", "position": "after_heading", "html": '<p style="color:red">Thanks</p>'},
            {"id": "b", "position": "end_of_section", "html": "   "},
        ]
        schedule = make_schedule(show_winners=True, winners_display={"custom_html": blocks, "grand": {"show": False}})
        EventScheduleTrack.objects.update(winner="")

        notes = preview_notes(schedule, winners_preview_payload(schedule))

        self.assertIn("Custom HTML block 1 (after the heading): the site leaves out style=.", texts(notes, "warning"))
        self.assertIn(
            "Custom HTML block 2 (at the end of the winners section) is empty, so it is not shown.",
            texts(notes, "info"),
        )
        self.assertIn(
            "Custom HTML shows only inside the winners section, so it is not shown either.", texts(notes, "info")
        )

    def test_custom_html_with_winners_to_show_needs_no_visibility_note(self):
        blocks = [{"id": "a", "position": "after_heading", "html": "<p>Thanks</p>"}]
        schedule = make_schedule(show_winners=True, winners_display={"custom_html": blocks})

        notes = texts(preview_notes(schedule, winners_preview_payload(schedule)))

        self.assertFalse([text for text in notes if text.startswith("Custom HTML")])
