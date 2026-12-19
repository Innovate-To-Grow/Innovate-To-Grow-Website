"""Turning Show winners on or off on the Winners display page. While typed confirmations are on (as in production) such
a Save waits for "show winners" or "hide winners" and, without it, comes back as submitted and writes nothing; a Save
that leaves Show winners as saved stays one click. The preview never asks (test_winners_display_preview)."""

from unittest.mock import patch

from django.contrib.admin.models import LogEntry
from django.contrib.messages import get_messages
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext

from apps.event.models import CurrentProjectSchedule
from apps.event.tests.admin.winners_display.cases import WinnersDisplayCase, schedule_admin

REFUSED_ON = "Type “show winners” to confirm turning Show winners on. Nothing was saved."
REFUSED_OFF = "Type “hide winners” to confirm turning Show winners off. Nothing was saved."


def opening_tag(html: str, marker: str) -> str:
    """The opening tag that carries ``marker`` (an attribute)."""
    index = html.index(marker)
    return html[html.rindex("<", 0, index) : html.index(">", index) + 1]


@override_settings(ADMIN_REQUIRE_CONFIRMATION=True, REQUEST_RATE_LIMITS_ENABLED=False)
class RevealConfirmationTest(WinnersDisplayCase):
    def save(self, **overrides):
        return self.client.post(self.page_url, self.form_data(action="save", **overrides))

    def set_saved(self, show_winners: bool):
        CurrentProjectSchedule.objects.filter(pk=self.schedule.pk).update(show_winners=show_winners)

    def assert_refused_writing_nothing(self, before, response, queries, message):
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, message, status_code=400)
        self.assertEqual([str(item) for item in get_messages(response.wsgi_request)], [message])
        tables = ("event_currentprojectschedule", "django_admin_log")
        writes = [
            q["sql"]
            for q in queries
            if q["sql"].lstrip().split(" ", 1)[0].upper() in {"INSERT", "UPDATE", "DELETE"}
            and any(table in q["sql"] for table in tables)
        ]
        self.assertEqual(writes, [])
        after = self.reload()
        self.assertEqual(
            (after.show_winners, after.winners_display, after.updated_at),
            (before.show_winners, before.winners_display, before.updated_at),
        )
        self.assertFalse(LogEntry.objects.exists())

    def test_a_save_that_leaves_show_winners_as_saved_needs_no_phrase(self):
        for shown in (False, True):
            with self.subTest(show_winners=shown):
                self.set_saved(shown)

                response = self.save(show_winners="on" if shown else None, heading=f"Champions {shown}")

                self.assertRedirects(response, self.page_url, fetch_redirect_response=False)
                schedule = self.reload()
                self.assertIs(schedule.show_winners, shown)
                self.assertEqual(schedule.winners_display, {"version": 1, "heading": f"Champions {shown}"})

    def test_turning_it_on_without_the_phrase_is_refused_and_writes_nothing(self):
        before = self.reload()
        for typed in (None, "", "   ", "hide winners", "show", "yes"):
            with self.subTest(typed=typed):
                with CaptureQueriesContext(connection) as queries:
                    response = self.save(show_winners="on", heading="Champions", reveal_confirm=typed)

                self.assert_refused_writing_nothing(before, response, queries, REFUSED_ON)

    def test_turning_it_off_without_the_phrase_is_refused_and_writes_nothing(self):
        self.set_saved(True)
        before = self.reload()
        for typed in (None, "show winners"):
            with self.subTest(typed=typed):
                with CaptureQueriesContext(connection) as queries:
                    response = self.save(grand_style="card", reveal_confirm=typed)

                self.assert_refused_writing_nothing(before, response, queries, REFUSED_OFF)

    def test_turning_it_on_with_the_phrase_saves(self):
        response = self.save(show_winners="on", grand_style="card", reveal_confirm="  Show Winners ")

        self.assertRedirects(response, self.page_url, fetch_redirect_response=False)
        schedule = self.reload()
        self.assertIs(schedule.show_winners, True)
        self.assertEqual(schedule.winners_display, {"version": 1, "grand": {"style": "card"}})
        self.assertEqual(
            LogEntry.objects.get().change_message,
            "Winners display: Show winners: off → on; Grand-award style: line → card",
        )

    def test_turning_it_off_with_the_phrase_saves(self):
        self.set_saved(True)

        response = self.save(reveal_confirm="hide winners")

        self.assertRedirects(response, self.page_url, fetch_redirect_response=False)
        self.assertIs(self.reload().show_winners, False)
        self.assertEqual(LogEntry.objects.get().change_message, "Winners display: Show winners: on → off")

    def test_a_refused_save_shows_the_page_as_submitted_with_the_box_open(self):
        response = self.save(show_winners="on", heading="Champions", reveal_confirm="yes")

        html = response.content.decode()
        self.assertIn("data-form-bound", html)
        self.assertIn("checked", opening_tag(html, 'name="show_winners"'))
        self.assertIn('value="Champions"', opening_tag(html, 'name="heading"'))
        box = opening_tag(html, "data-reveal-confirm")
        self.assertIn('data-saved="false"', box)
        self.assertNotIn("hidden", box)
        self.assertIn("Type <strong>“show winners”</strong> to confirm:", html)
        typed = opening_tag(html, 'name="reveal_confirm"')
        self.assertIn('aria-invalid="true"', typed)
        self.assertNotIn("value=", typed)
        self.assertNotContains(response, "Review the highlighted settings", status_code=400)

    def test_the_page_offers_the_phrase_for_the_change_it_would_make(self):
        cases = (
            (False, "show winners", "Saving turns Show winners on"),
            (True, "hide winners", "turns Show winners off"),
        )
        for shown, phrase, note in cases:
            with self.subTest(show_winners=shown):
                self.set_saved(shown)

                html = self.client.get(self.page_url).content.decode()

                box = opening_tag(html, "data-reveal-confirm")
                self.assertIn(f'data-saved="{str(shown).lower()}"', box)
                self.assertIn("hidden", box)
                self.assertIn(f"Type <strong>“{phrase}”</strong> to confirm:", html)
                self.assertIn(note, html)
                self.assertNotIn("aria-invalid", opening_tag(html, 'name="reveal_confirm"'))

    def test_invalid_settings_are_reported_first_with_the_box_open(self):
        response = self.save(show_winners="on", heading="H" * 61)

        self.assertContains(response, "Review the highlighted settings. Nothing was saved.", status_code=400)
        self.assertNotContains(response, REFUSED_ON, status_code=400)
        html = response.content.decode()
        self.assertNotIn("hidden", opening_tag(html, "data-reveal-confirm"))
        self.assertNotIn("aria-invalid", opening_tag(html, 'name="reveal_confirm"'))
        self.assertIs(self.reload().show_winners, False)

    def test_admins_who_can_only_view_get_no_box(self):
        with patch.object(type(schedule_admin()), "has_change_permission", return_value=False):
            response = self.client.get(self.page_url)

        self.assertNotContains(response, "data-reveal-confirm")


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class RevealConfirmationOffTest(WinnersDisplayCase):
    def test_with_typed_confirmations_off_show_winners_saves_in_one_click(self):
        self.assertNotContains(self.client.get(self.page_url), "data-reveal-confirm")

        response = self.client.post(self.page_url, self.form_data(action="save", show_winners="on"))

        self.assertRedirects(response, self.page_url, fetch_redirect_response=False)
        self.assertIs(self.reload().show_winners, True)
