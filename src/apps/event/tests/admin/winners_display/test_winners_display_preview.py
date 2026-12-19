"""The Winners display live preview: the unsaved form checked like Save and answered as JSON, read only, admins only."""

import uuid
from unittest.mock import patch

from django.conf import settings
from django.contrib.admin.models import LogEntry
from django.db import connection
from django.test import Client, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import resolve, reverse

from apps.core.services.request_limits.classification.scopes import classify_route
from apps.event.models import CurrentProjectSchedule
from apps.event.tests.admin.winners_display.cases import PREVIEW, WinnersDisplayCase, schedule_admin
from apps.event.tests.helpers import make_member
from apps.event.tests.helpers.schedules import GRAND_WINNERS


class WinnersDisplayPreviewTest(WinnersDisplayCase):
    def test_unsaved_settings_come_back_applied_with_the_winners_even_while_hidden(self):
        response = self.client.post(
            self.preview_url, self.form_data(grand_style="card", heading="Champions", award_label_CSE="Software Prize")
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        payload = data["payload"]
        self.assertIs(payload["show_winners"], False)
        self.assertEqual(payload["grand_winners"], GRAND_WINNERS)
        self.assertEqual(payload["sections"][0]["tracks"][0]["winner"], "CAP-203: Power Aspire")
        self.assertEqual(payload["winners_display"]["grand"], {"show": True, "style": "card"})
        self.assertEqual(payload["winners_display"]["heading"], "Champions")
        self.assertEqual(payload["winners_display"]["award_labels"], {"CSE": "Software Prize"})
        notes = [note["text"] for note in data["notes"]]
        self.assertIn("CSE label: typed here (Software Prize).", notes)
        self.assertIn("Show winners is off: visitors see no winners section.", notes)

    def test_unsaved_text_sizes_come_back_for_every_part(self):
        response = self.client.post(
            self.preview_url, self.form_data(size_heading="large", size_grand_label="small", size_track="extra_large")
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["payload"]["winners_display"]["sizes"],
            {"heading": "large", "grand_label": "small", "grand_winner": "default", "track": "extra_large"},
        )
        self.assertEqual(self.reload().winners_display, {})

    @override_settings(REQUEST_RATE_LIMITS_ENABLED=False)
    def test_nothing_is_written_logged_or_synced(self):
        before = self.reload()
        with (
            patch("apps.event.admin.schedule.sheet_pull.sync_schedule") as sync,
            CaptureQueriesContext(connection) as queries,
        ):
            response = self.client.post(self.preview_url, self.form_data(show_winners="on", grand_style="large"))

        self.assertEqual(response.status_code, 200)
        writes = [
            q["sql"] for q in queries if q["sql"].lstrip().split(" ", 1)[0].upper() in {"INSERT", "UPDATE", "DELETE"}
        ]
        self.assertEqual(writes, [])
        after = self.reload()
        self.assertEqual(
            (after.show_winners, after.winners_display, after.updated_at),
            (before.show_winners, before.winners_display, before.updated_at),
        )
        self.assertFalse(LogEntry.objects.exists())
        sync.assert_not_called()

    @override_settings(ADMIN_REQUIRE_CONFIRMATION=True, REQUEST_RATE_LIMITS_ENABLED=False)
    def test_turning_show_winners_on_or_off_needs_no_typed_phrase(self):
        """Only Save asks for "show winners" / "hide winners"; the preview answers the same with or without it."""
        for saved in (False, True):
            with self.subTest(saved=saved):
                CurrentProjectSchedule.objects.filter(pk=self.schedule.pk).update(show_winners=saved)
                toggled = self.form_data(show_winners=None if saved else "on")

                response = self.client.post(self.preview_url, toggled)
                typed = self.client.post(self.preview_url, {**toggled, "reveal_confirm": "show winners"})

                self.assertEqual(response.status_code, 200)
                self.assertIs(response.json()["payload"]["show_winners"], not saved)
                self.assertEqual((typed.status_code, typed.json()), (200, response.json()))
                self.assertIs(self.reload().show_winners, saved)
                self.assertFalse(LogEntry.objects.exists())

    def test_the_answer_is_never_cached(self):
        response = self.client.post(self.preview_url, self.form_data())

        self.assertIn("no-store", response["Cache-Control"])

    def test_invalid_settings_answer_400_with_the_field_errors(self):
        data = self.form_data(heading="H" * 61, grand_style="hero", size_grand_winner="giant")
        response = self.client.post(self.preview_url, data)

        self.assertEqual(response.status_code, 400)
        errors = response.json()["errors"]
        self.assertEqual(errors["heading"], ["Ensure this value has at most 60 characters (it has 61)."])
        self.assertEqual(set(errors), {"heading", "grand_style", "size_grand_winner"})

    def test_post_only(self):
        self.assertEqual(self.client.get(self.preview_url).status_code, 405)
        self.assertEqual(self.client.put(self.preview_url).status_code, 405)

    def test_csrf_token_is_required(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)

        self.assertEqual(csrf_client.post(self.preview_url, self.form_data()).status_code, 403)

    def test_change_permission_is_required(self):
        with patch.object(type(schedule_admin()), "has_change_permission", return_value=False):
            self.assertEqual(self.client.post(self.preview_url, self.form_data()).status_code, 403)

    def test_non_admins_are_sent_to_sign_in(self):
        self.client.force_login(make_member(email="plain-winners@example.com"))

        response = self.client.post(self.preview_url, self.form_data())

        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_unknown_schedule_is_404(self):
        response = self.client.post(reverse(PREVIEW, args=[uuid.uuid4()]), self.form_data())

        self.assertEqual(response.status_code, 404)

    def test_request_limiter_counts_it_as_staff_polling(self):
        match = resolve(self.preview_url)

        found = classify_route(match.func, match.view_name, "POST")

        self.assertEqual((found.scope, found.source), ("staff-polling", "route"))
        self.assertEqual(settings.REQUEST_RATE_LIMITS["scopes"]["staff-polling"]["tier"], "p2")
