"""D-2: update_winners_display changes a schedule's winners display at write access, validated by the Winners display
page's own form: only what the call gives changes, the admin history and the call log record it, and a rollback puts
it back. Every refusal saves nothing."""

from unittest.mock import patch

from django.contrib.admin.models import CHANGE, LogEntry

from apps.event.admin.schedule.project_schedule import CurrentProjectScheduleAdmin
from apps.event.models import CurrentProjectSchedule
from apps.event.services.schedule_display import normalize_winners_display
from apps.event.tests.helpers.schedules import make_winners_schedule
from apps.mcp_server.models import McpCallLog, McpChange
from apps.mcp_server.services.audit.rollback import rollback_call

from ...admin_tools.support import AdminToolTestCase

SAVED = "Saved. Visitors see the change within about 1–6 minutes (the site's CDN cache)."


class WinnersUpdateCase(AdminToolTestCase):
    access_level = "write"

    def setUp(self):
        super().setUp()
        self.schedule = make_winners_schedule(show_winners=False)

    def update(self, **changes):
        return self.ok("update_winners_display", {"schedule_id": str(self.schedule.pk), **changes})

    def saved(self) -> dict:
        return CurrentProjectSchedule.objects.values("show_winners", "winners_display").get(pk=self.schedule.pk)

    def refused(self, **changes) -> str:
        before = self.saved()
        message = self.fails("update_winners_display", {"schedule_id": str(self.schedule.pk), **changes})
        self.assertEqual(self.saved(), before)
        self.assertFalse(McpChange.objects.exists())
        return message

    def display(self) -> dict:
        return normalize_winners_display(self.saved()["winners_display"])


class UpdateDisplayTests(WinnersUpdateCase):
    def test_display_changes_save_at_write_and_are_logged(self):
        data = self.update(
            heading="And the winners are",
            grand={"style": "card"},
            award_labels={"CSE": "Software Award"},
            sizes={"heading": "large"},
        )

        expected = [
            "Heading: 'Winners!' → 'And the winners are'",
            "Grand-award style: line → card",
            "CSE label: '' → 'Software Award'",
            "Heading text size: default → large",
        ]
        self.assertEqual((data["changed"], data["changes"], data["message"]), (True, expected, SAVED))
        self.assertEqual(data["display"], self.display())
        self.assertEqual((self.display()["grand"]["style"], self.saved()["show_winners"]), ("card", False))
        entry = LogEntry.objects.get(object_id=str(self.schedule.pk), action_flag=CHANGE)
        self.assertEqual(entry.change_message, "Winners display: " + "; ".join(expected))
        self.assertEqual(McpCallLog.objects.latest("created_at").reversibility, McpCallLog.Reversibility.FULL)

    def test_only_what_the_call_gives_changes_and_a_rollback_puts_it_back(self):
        self.update(heading="Our winners")
        data = self.update(tracks={"show": False})

        self.assertEqual(data["changes"], ["Track winners: shown → hidden"])
        self.assertEqual(data["display"]["heading"], "Our winners")
        rollback_call(McpCallLog.objects.latest("created_at"), actor=self.admin)
        self.assertEqual((self.display()["heading"], self.display()["tracks"]["show"]), ("Our winners", True))

    def test_the_saved_settings_again_save_nothing(self):
        data = self.update(heading="Winners!", grand={"show": True, "style": "line"}, show_winners=False)

        self.assertEqual((data["changed"], data["message"]), (False, "Nothing changed, so nothing was saved."))
        self.assertFalse(McpChange.objects.exists())
        self.assertFalse(LogEntry.objects.exists())
        self.assertEqual(McpCallLog.objects.latest("created_at").reversibility, McpCallLog.Reversibility.NONE)

    def test_values_the_page_would_refuse_save_nothing(self):
        self.assertIn("grand.style: Select a valid choice", self.refused(grand={"style": "fancy"}))
        self.assertIn("sizes.heading: Select a valid choice", self.refused(sizes={"heading": "huge"}))
        self.assertIn("heading: Ensure this value has at most 60 characters", self.refused(heading="x" * 61))
        self.assertIn("award_labels.CSE: Ensure this value", self.refused(award_labels={"CSE": "x" * 81}))

    def test_arguments_it_does_not_know_save_nothing(self):
        self.assertIn("award_labels takes no 'XYZ' (it takes CAP, CSE)", self.refused(award_labels={"XYZ": "Prize"}))
        self.assertIn("update_winners_display takes no 'colour'", self.refused(colour="gold"))
        self.assertIn("grand takes no 'size' (it takes show, style)", self.refused(grand={"size": "large"}))
        self.assertIn("'grand' must be an object", self.refused(grand="card"))
        self.assertIn("'show_event_name' must be true or false", self.refused(show_event_name="yes"))
        self.assertIn("'heading' must be a string", self.refused(heading=5))
        self.assertIn("valid schedule_id UUID", self.fails("update_winners_display", {"heading": "Hi"}))

    def test_it_needs_the_admins_change_permission_and_write_access(self):
        with patch.object(CurrentProjectScheduleAdmin, "has_change_permission", return_value=False):
            self.assertIn("does not allow you to change", self.refused(heading="Hi"))

        self.grant("read")
        self.refused(heading="Hi")
