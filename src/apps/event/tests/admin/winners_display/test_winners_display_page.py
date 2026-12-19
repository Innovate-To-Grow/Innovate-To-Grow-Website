"""The Winners display page: who can open it, what it carries for the preview, and the change form's summary."""

import json
import uuid
from unittest.mock import patch

from django.test import override_settings
from django.urls import reverse

from apps.event.tests.admin.winners_display.cases import PAGE, WinnersDisplayCase, schedule_admin
from apps.event.tests.helpers import make_member


@override_settings(FRONTEND_URL="https://i2g.example.edu/")
class WinnersDisplayPageTest(WinnersDisplayCase):
    def test_page_shows_the_form_and_the_preview_panel(self):
        response = self.client.get(self.page_url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "admin/event/currentprojectschedule/winners_display.html")
        for name in ("show_winners", "heading", "show_event_name", "grand_show", "grand_style", "tracks_show"):
            self.assertContains(response, f'name="{name}"')
        self.assertContains(response, 'name="award_label_CAP"')
        self.assertContains(response, "From the sheet: TriCal Engineering Award")
        self.assertContains(response, "Default: Software Award")
        self.assertContains(response, f'data-preview-url="{self.preview_url}"')
        self.assertContains(response, 'data-preview-base="https://i2g.example.edu"')
        self.assertNotContains(response, "srcdoc")

    def test_scripts_load_in_order_after_the_request_backoff(self):
        html = self.client.get(self.page_url).content.decode()

        order = [
            "admin/js/poll-backoff.js",
            "schedule_admin/winners_display_frame.js",
            "schedule_admin/winners_display_form.js",
            "schedule_admin/winners_display_custom_html.js",
            "schedule_admin/winners_display_placeholders.js",
            "schedule_admin/winners_display_preview.js",
        ]
        self.assertEqual(sorted(order, key=html.index), order)

    def test_saved_settings_and_defaults_are_embedded_for_the_first_render(self):
        self.schedule.winners_display = {"version": 1, "grand": {"style": "card"}}
        self.schedule.save()

        response = self.client.get(self.page_url)

        saved = json.loads(response.context["saved_preview"] and _json_script(response, "winners-display-saved"))
        self.assertEqual(saved["payload"]["winners_display"]["grand"]["style"], "card")
        self.assertEqual(saved["payload"]["grand_winners"][0]["award"], "TriCal Engineering Award")
        self.assertIn("Show winners is off: visitors see no winners section.", [n["text"] for n in saved["notes"]])
        defaults = json.loads(_json_script(response, "winners-display-defaults"))
        self.assertEqual(defaults["grand"], {"show": True, "style": "line"})
        self.assertEqual(set(defaults["sizes"].values()), {"default"})

    def test_text_sizes_group_has_a_labelled_drop_down_per_part_set_to_the_saved_size(self):
        self.schedule.winners_display = {"version": 1, "sizes": {"grand_winner": "extra_large"}}
        self.schedule.save()

        response = self.client.get(self.page_url)

        self.assertContains(response, '<h2 id="winners-sizes-heading">Text sizes</h2>', html=True)
        for name, label in [("heading", "Heading"), ("grand_label", "Grand award labels"), ("track", "Track winners")]:
            self.assertContains(response, f'<label for="id_size_{name}">{label}</label>', html=True)
            self.assertContains(response, f'id="id_size_{name}_helptext"')
        self.assertContains(response, 'name="size_grand_winner"', count=1)
        self.assertContains(response, '<option value="extra_large" selected>Extra large</option>', html=True, count=1)
        self.assertContains(response, '<option value="default" selected>Default</option>', html=True, count=3)

    def test_view_only_admins_see_the_saved_settings_but_cannot_change_them(self):
        with patch.object(type(schedule_admin()), "has_change_permission", return_value=False):
            response = self.client.get(self.page_url)
            refused = self.client.post(self.page_url, self.form_data(action="save", show_winners="on"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<fieldset disabled>")
        self.assertNotContains(response, "data-preview-url")
        self.assertContains(response, "You can view these settings but not change them.")
        self.assertEqual(refused.status_code, 403)
        self.assertIs(self.reload().show_winners, False)

    def test_refusals(self):
        self.assertEqual(self.client.put(self.page_url).status_code, 405)
        self.assertEqual(self.client.get(reverse(PAGE, args=[uuid.uuid4()])).status_code, 404)
        with patch.object(type(schedule_admin()), "has_view_permission", return_value=False):
            self.assertEqual(self.client.get(self.page_url).status_code, 403)
        self.client.force_login(make_member(email="plain-page@example.com"))
        response = self.client.get(self.page_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_public_link_names_the_schedule_unless_it_is_the_active_one(self):
        self.assertTrue(self.schedule.is_active)
        self.assertContains(self.client.get(self.page_url), 'href="https://i2g.example.edu/schedule"')

        self.schedule.is_active = False
        self.schedule.save()

        self.assertContains(
            self.client.get(self.page_url), f'href="https://i2g.example.edu/schedule?schedule_id={self.schedule.pk}"'
        )


class WinnersDisplayChangeFormTest(WinnersDisplayCase):
    def test_change_form_shows_the_summary_and_the_button_but_no_show_winners_checkbox(self):
        response = self.client.get(reverse("admin:event_currentprojectschedule_change", args=[self.schedule.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Hidden · Line style · Labels from the sheet")
        self.assertContains(response, f'href="{self.page_url}"')
        self.assertNotContains(response, 'name="show_winners"')

    def test_row_and_detail_action_open_the_page(self):
        url = reverse("admin:event_currentprojectschedule_open_winners_display", args=[self.schedule.pk])

        self.assertRedirects(self.client.get(url), self.page_url)
        response = self.client.get(
            reverse("admin:event_currentprojectschedule_open_winners_display", args=[uuid.uuid4()])
        )
        self.assertRedirects(response, reverse("admin:event_currentprojectschedule_changelist"))

    def test_changelist_offers_the_action_on_each_row(self):
        response = self.client.get(reverse("admin:event_currentprojectschedule_changelist"))

        self.assertContains(
            response, reverse("admin:event_currentprojectschedule_open_winners_display", args=[self.schedule.pk])
        )


def _json_script(response, element_id: str) -> str:
    html = response.content.decode()
    start = html.index(f'<script id="{element_id}" type="application/json">') + len(
        f'<script id="{element_id}" type="application/json">'
    )
    return html[start : html.index("</script>", start)]
