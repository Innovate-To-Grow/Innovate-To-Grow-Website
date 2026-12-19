"""The Winners display page's help with custom HTML: the table of synced info and its values, the data behind the
Insert synced info and Start from an example buttons, and the preview's values for the unsaved settings."""

import json

from apps.event.models import EventScheduleTrack
from apps.event.services.schedule_display import CUSTOM_HTML_EXAMPLES
from apps.event.tests.admin.winners_display.cases import WinnersDisplayCase


def json_script(html: str, element_id: str):
    opening = f'<script id="{element_id}" type="application/json">'
    start = html.index(opening) + len(opening)
    return json.loads(html[start : html.index("</script>", start)])


def titles(groups) -> list[str]:
    return [group["title"] for group in groups]


class WinnersDisplayPlaceholdersTest(WinnersDisplayCase):
    def test_the_table_lists_the_synced_info_with_its_values_now(self):
        response = self.client.get(self.page_url)

        self.assertContains(response, "Synced info you can insert, and what it shows now")
        self.assertContains(response, '<th scope="rowgroup" colspan="3">Grand award 2 (CSE)</th>', html=True)
        for token, value in [
            ("{{winner 1}}", "CAP-202: Once Upon a Spine"),
            ("{{winner 1 name}}", "Once Upon a Spine"),
            ("{{award 2}}", "Software Award"),
            ("{{track winner 1}}", "CAP-203: Power Aspire"),
            ("{{track 1}}", "Track 1"),
        ]:
            self.assertContains(response, f'<td data-placeholder-now="{token}">{value}</td>', html=True)
        self.assertContains(response, "<code>{{Winner 1}}</code>, <code>{{winner_1}}</code>")
        self.assertNotContains(response, "data-placeholder-none")

    def test_the_page_carries_the_synced_info_and_the_examples_for_the_buttons(self):
        html = self.client.get(self.page_url).content.decode()

        groups = json_script(html, "winners-display-saved")["placeholders"]
        expected = ["This event", "Grand award 1 (CAP)", "Grand award 2 (CSE)", "Track winner 1 (CAP)"]
        self.assertEqual(titles(groups), expected)
        self.assertEqual(json_script(html, "winners-custom-html-examples"), list(CUSTOM_HTML_EXAMPLES))
        template = html[html.index("<template data-custom-html-template>") :]
        for hook in ("data-custom-html-examples", "data-placeholder-insert", "data-placeholder-chips"):
            self.assertIn(hook, template)
        self.assertIn("<summary>Insert synced info</summary>", template)
        self.assertIn('placeholder="&lt;p&gt;Type HTML here, or start from an example above.&lt;/p&gt;"', template)

    def test_a_schedule_without_winners_lists_only_the_event(self):
        self.schedule.grand_winners = []
        self.schedule.save()
        EventScheduleTrack.objects.filter(section__config=self.schedule).update(winner="")

        response = self.client.get(self.page_url)

        self.assertContains(response, "No winners are synced yet")
        groups = json_script(response.content.decode(), "winners-display-saved")["placeholders"]
        self.assertEqual(titles(groups), ["This event"])

    def test_the_preview_answers_with_the_values_of_the_unsaved_settings(self):
        response = self.client.post(self.preview_url, self.form_data(heading="Champions", award_label_CSE="Prize"))

        groups = response.json()["placeholders"]
        found = {entry["token"]: entry["value"] for group in groups for entry in group["entries"]}
        self.assertEqual(
            [found["{{heading}}"], found["{{award 1}}"], found["{{award 2}}"]],
            ["Champions", "TriCal Engineering Award", "Prize"],
        )
        self.assertEqual(self.reload().winners_display, {})
