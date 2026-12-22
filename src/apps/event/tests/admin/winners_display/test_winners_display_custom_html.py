"""The Winners display page's custom HTML blocks: the rows and the new block's example, Save (stored as typed, in page
order, no typed phrase unless Show winners changes), validation, and the preview's sanitized blocks and notes."""

from unittest.mock import patch

from django.contrib.admin.models import LogEntry
from django.test import override_settings
from django.utils.html import escape

from apps.event.models import CurrentProjectSchedule
from apps.event.services.schedule_display import CUSTOM_HTML_EXAMPLE
from apps.event.tests.admin.winners_display.cases import WinnersDisplayCase, block_data, schedule_admin

SAVED = [
    {"id": "thanks", "position": "after_heading", "html": "<p>Thanks to our judges</p>", "enabled": True},
    {"id": "logos", "position": "end_of_section", "html": "<p>Sponsors</p>", "enabled": False},
]


class CustomHtmlCase(WinnersDisplayCase):
    def store(self, blocks):
        CurrentProjectSchedule.objects.filter(pk=self.schedule.pk).update(
            winners_display={"version": 1, "custom_html": blocks}
        )

    def data(self, *blocks, **overrides):
        """The form with ``blocks`` (keyword arguments of ``block_data``) as blocks 0, 1, …"""
        data = self.form_data(**overrides)
        for index, block in enumerate(blocks):
            data |= block_data(index, **block)
        return data


class CustomHtmlPageTest(CustomHtmlCase):
    def test_saved_blocks_render_as_rows_with_their_settings(self):
        self.store(SAVED)

        response = self.client.get(self.page_url)

        rows = response.context["custom_html_rows"]
        self.assertEqual([row["number"] for row in rows], [1, 2])
        self.assertEqual([row["position"].value() for row in rows], ["after_heading", "end_of_section"])
        self.assertEqual([row["enabled"].value() for row in rows], [True, False])
        self.assertContains(response, 'name="custom_html-1-html"')
        self.assertContains(response, escape("<p>Thanks to our judges</p>"))
        self.assertContains(response, '<option value="between_grand_and_tracks">Before the track winners</option>')
        self.assertContains(response, 'data-max-blocks="10"')

    def test_a_new_block_starts_as_the_example(self):
        html = self.client.get(self.page_url).content.decode()

        start = html.index("<template data-custom-html-template>")
        template = html[start : html.index("</template>", start)]
        self.assertIn('name="custom_html-__index__-html"', template)
        self.assertIn(escape('<div class="itg-well schedule-winners-custom-center">'), template)
        self.assertIn(escape(CUSTOM_HTML_EXAMPLE.splitlines()[0]), template)
        self.assertIn('<option value="end_of_section" selected>', template)
        self.assertIn('placeholder="&lt;p&gt;Type HTML here, or start from an example above.&lt;/p&gt;"', template)
        self.assertIn("data-custom-html-add", html)
        self.assertIn("No custom HTML yet.", html)

    def test_view_only_admins_see_the_blocks_but_cannot_add_or_save_them(self):
        self.store(SAVED)
        with patch.object(type(schedule_admin()), "has_change_permission", return_value=False):
            response = self.client.get(self.page_url)
            refused = self.client.post(self.page_url, self.data({"html": "<p>New</p>"}, action="save"))

        self.assertContains(response, 'name="custom_html-0-html"')
        self.assertNotContains(response, "data-custom-html-add")
        self.assertEqual(refused.status_code, 403)
        self.assertEqual(self.reload().winners_display["custom_html"], SAVED)


@override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
class CustomHtmlSaveTest(CustomHtmlCase):
    def save(self, *blocks, **overrides):
        return self.client.post(self.page_url, self.data(*blocks, action="save", **overrides))

    def test_blocks_save_in_page_order_with_one_click(self):
        response = self.save(
            {"html": "<p>First</p>", "position": "before_heading", "block_id": "first"},
            {"html": "<p>Second</p>", "enabled": False, "block_id": "second"},
        )

        self.assertRedirects(response, self.page_url, fetch_redirect_response=False)
        first = {"id": "first", "position": "before_heading", "html": "<p>First</p>", "enabled": True}
        second = {"id": "second", "position": "end_of_section", "html": "<p>Second</p>", "enabled": False}
        self.assertEqual(self.reload().winners_display, {"version": 1, "custom_html": [first, second]})
        self.assertEqual(
            LogEntry.objects.get().change_message,
            "Winners display: Custom HTML block 1 added (before the heading); "
            "Custom HTML block 2 added (at the end of the winners section)",
        )

    def test_html_is_stored_as_typed_and_sanitized_only_on_its_way_out(self):
        self.save({"html": '<!-- note -->\r\n<p onclick="x()">Hi</p>', "block_id": "a"})

        stored = self.reload().winners_display["custom_html"][0]["html"]
        self.assertEqual(stored, '<!-- note -->\n<p onclick="x()">Hi</p>')

    def test_blocks_follow_the_numbers_of_their_fields(self):
        data = self.form_data(action="save")
        for index, block_id in ((10, "c"), (2, "b"), (0, "a")):
            data |= block_data(index, block_id=block_id)

        self.client.post(self.page_url, data)

        self.assertEqual([block["id"] for block in self.reload().winners_display["custom_html"]], ["a", "b", "c"])

    def test_a_block_left_out_of_the_form_is_removed(self):
        self.store(SAVED)

        self.save({"html": "<p>Sponsors</p>", "enabled": False, "block_id": "logos"})

        self.assertEqual(self.reload().winners_display, {"version": 1, "custom_html": [SAVED[1]]})
        expected = "Winners display: Custom HTML block removed (after the heading)"
        self.assertEqual(LogEntry.objects.get().change_message, expected)

    def test_line_breaks_count_once_against_the_length_limit(self):
        typed = "\r\n".join(["x" * 99] * 200)  # 20,198 characters as sent, 19,999 as stored

        self.assertRedirects(self.save({"html": typed}), self.page_url, fetch_redirect_response=False)
        self.assertEqual(len(self.reload().winners_display["custom_html"][0]["html"]), 19_999)

    def test_too_long_html_unknown_positions_and_an_eleventh_block_are_refused(self):
        response = self.save({"html": "x" * 20_001}, {"position": "sidebar"})
        too_many = self.save(*[{"html": f"<p>{index}</p>"} for index in range(11)])

        self.assertContains(response, "Ensure this value has at most 20000 characters (it has 20001).", status_code=400)
        self.assertContains(response, "sidebar is not one of the available choices.", status_code=400)
        self.assertContains(too_many, "The section takes at most 10 custom HTML blocks.", status_code=400)
        self.assertEqual(self.reload().winners_display, {})
        self.assertFalse(LogEntry.objects.exists())

    def test_turning_show_winners_on_with_new_blocks_still_needs_its_phrase(self):
        refused = self.save({"html": "<p>Hi</p>"}, show_winners="on")
        self.assertEqual(refused.status_code, 400)
        self.assertEqual(self.reload().winners_display, {})

        self.save({"html": "<p>Hi</p>"}, show_winners="on", reveal_confirm="show winners")

        schedule = self.reload()
        self.assertIs(schedule.show_winners, True)
        self.assertEqual(len(schedule.winners_display["custom_html"]), 1)


class CustomHtmlPreviewTest(CustomHtmlCase):
    def test_the_preview_shows_the_unsaved_blocks_sanitized_with_notes(self):
        data = self.data(
            {"html": '<p onclick="x()">Hi</p>', "position": "after_grand_awards", "block_id": "a"},
            {"html": "<p>Off</p>", "enabled": False, "block_id": "b"},
        )

        response = self.client.post(self.preview_url, data)

        self.assertEqual(response.status_code, 200)
        body = response.json()
        shown = [{"id": "a", "position": "after_grand_awards", "html": "<p>Hi</p>", "enabled": True}]
        self.assertEqual(body["payload"]["winners_display"]["custom_html"], shown)
        note = "Custom HTML block 1 (after the grand awards): the site leaves out onclick=."
        self.assertIn({"level": "warning", "text": note}, body["notes"])
        self.assertEqual(self.reload().winners_display, {})

    def test_invalid_blocks_answer_400_with_their_field_errors(self):
        response = self.client.post(self.preview_url, self.data({"html": "x" * 20_001, "position": "sidebar"}))
        too_many = self.client.post(self.preview_url, self.data(*[{"block_id": f"b{index}"} for index in range(11)]))

        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.json()["errors"]), {"custom_html-0-html", "custom_html-0-position"})
        self.assertEqual(too_many.json()["errors"], {"__all__": ["The section takes at most 10 custom HTML blocks."]})
