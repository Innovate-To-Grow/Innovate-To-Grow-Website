"""D-2: turning Show winners on or off over MCP, the counterpart of the Winners display page's typed phrase, stops for
an Admin's approval and needs full access. Custom HTML blocks are added, changed by id and removed as on the page."""

from apps.event.models import CurrentProjectSchedule
from apps.mcp_server.tests.helpers import decide

from .test_winners_update import WinnersUpdateCase


class RevealTests(WinnersUpdateCase):
    access_level = "full"

    def test_turning_winners_on_waits_for_an_admins_approval(self):
        asked = self.update(show_winners=True, heading="Congratulations!")

        self.assertEqual(asked["status"], "approval_required")
        self.assertEqual(asked["reason"], "Turns Show winners on: visitors will see this event's winners.")
        self.assertEqual(asked["preview"]["changes"][0], "Show winners: off → on")
        self.assertFalse(self.saved()["show_winners"])

        decide(asked, self.admin)
        data = self.update(show_winners=True, heading="Congratulations!")

        self.assertEqual((data["changed"], data["show_winners"]), (True, True))
        self.assertEqual((self.saved()["show_winners"], self.display()["heading"]), (True, "Congratulations!"))

    def test_hiding_them_waits_too(self):
        CurrentProjectSchedule.objects.filter(pk=self.schedule.pk).update(show_winners=True)

        asked = self.update(show_winners=False)

        self.assertIn("Turns Show winners off", asked["reason"])
        self.assertTrue(self.saved()["show_winners"])

    def test_at_write_access_the_reveal_is_refused(self):
        self.grant("write")

        message = self.refused(show_winners=True, heading="Congratulations!")

        self.assertTrue(message.startswith("Nothing was changed. This change is destructive (Turns Show winners on"))

    def test_show_winners_left_as_saved_needs_no_approval(self):
        data = self.update(show_winners=False, heading="Soon")

        self.assertEqual((data["changed"], data["changes"]), (True, ["Heading: 'Winners!' → 'Soon'"]))


class CustomHtmlTests(WinnersUpdateCase):
    def test_blocks_are_added_changed_by_id_and_removed(self):
        added = self.update(custom_html=[{"html": "<p>Thank you, sponsors!</p>"}])
        block = added["display"]["custom_html"][0]

        self.assertEqual((block["position"], block["enabled"], bool(block["id"])), ("end_of_section", True, True))
        self.assertEqual(added["changes"], ["Custom HTML block 1 added (at the end of the winners section)"])

        moved = self.update(custom_html=[{"id": block["id"], "position": "after_heading"}])

        self.assertEqual(moved["display"]["custom_html"][0]["html"], "<p>Thank you, sponsors!</p>")
        self.assertEqual(
            moved["changes"], ["Custom HTML block 1 moved: at the end of the winners section → after the heading"]
        )
        self.assertEqual(self.update(custom_html=[])["display"]["custom_html"], [])

    def test_blocks_the_page_would_refuse_save_nothing(self):
        self.assertIn("at most 10 custom HTML blocks", self.refused(custom_html=[{"html": "<p>x</p>"}] * 11))
        too_long = self.refused(custom_html=[{"html": "x" * 20_001}])
        self.assertIn("custom_html[0].html: Ensure this value has at most 20000 characters", too_long)
        self.assertIn("custom_html[0].position: Select a valid choice", self.refused(custom_html=[{"position": "top"}]))
        self.assertIn("'custom_html' must be the list of blocks", self.refused(custom_html={"html": "x"}))
        self.assertIn("custom_html[0] takes no 'css'", self.refused(custom_html=[{"css": "x"}]))
        self.assertIn("'custom_html[0].enabled' must be true or false", self.refused(custom_html=[{"enabled": 1}]))
