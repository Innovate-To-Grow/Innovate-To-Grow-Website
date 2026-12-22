"""D-2: get_winners_display reads a schedule's winners settings as the Winners display page shows them, at read
access, counted as one record. Custom HTML too long for one result comes without its HTML, with where to read it."""

from unittest.mock import patch

from apps.event.admin.schedule.project_schedule import CurrentProjectScheduleAdmin
from apps.event.models import CurrentProjectSchedule
from apps.event.tests.helpers.schedules import make_winners_schedule
from apps.mcp_server.models import McpCallLog

from ...admin_tools.support import AdminToolTestCase


class GetWinnersDisplayTests(AdminToolTestCase):
    access_level = "read"

    def setUp(self):
        super().setUp()
        self.schedule = make_winners_schedule(show_winners=False)

    def test_the_active_schedule_reads_as_the_page_shows_it(self):
        data = self.ok("get_winners_display")

        self.assertEqual((data["schedule_id"], data["is_active"]), (str(self.schedule.pk), True))
        self.assertFalse(data["show_winners"])
        self.assertEqual(data["summary"], "Hidden · Line style · Labels from the sheet")
        display = data["display"]
        self.assertEqual((display["heading"], display["grand"]), ("Winners!", {"show": True, "style": "line"}))
        labels = {item["code"]: item for item in data["award_labels"]}
        self.assertEqual((labels["CAP"]["label"], labels["CAP"]["source"]), ("TriCal Engineering Award", "sheet"))
        self.assertEqual((labels["CSE"]["source"], labels["CSE"]["class_name"]), ("default", "Software Engineering"))
        self.assertIn("Show winners is off: visitors see no winners section.", [note["text"] for note in data["notes"]])
        self.assertEqual(data["placeholders"]["{{winner 1}}"], "CAP-202: Once Upon a Spine")
        self.assertEqual(data["placeholders"]["{{track winner 1}}"], "CAP-203: Power Aspire")
        self.assertIn("card", data["choices"]["grand_style"])
        self.assertTrue(data["admin_url"].endswith(f"/currentprojectschedule/{self.schedule.pk}/winners-display/"))
        self.assertTrue(data["public_url"].endswith("/schedule"))
        self.assertEqual(McpCallLog.objects.latest("created_at").rows_read, 1)

    def test_another_schedule_reads_by_id(self):
        other = make_winners_schedule("2025 Spring I2G Event", is_active=False, show_winners=True)

        data = self.ok("get_winners_display", {"schedule_id": str(other.pk)})

        self.assertEqual((data["schedule_name"], data["show_winners"]), ("2025 Spring I2G Event", True))
        self.assertTrue(data["public_url"].endswith(f"/schedule?schedule_id={other.pk}"))

    def test_bad_references_are_refused(self):
        self.assertIn("valid schedule_id UUID", self.fails("get_winners_display", {"schedule_id": "fall"}))
        missing = {"schedule_id": "00000000-0000-0000-0000-000000000000"}
        self.assertIn("No schedule has that schedule_id", self.fails("get_winners_display", missing))
        unknown = self.fails("get_winners_display", {"event": "fall"})
        self.assertIn("event", unknown)
        self.assertIn("schedule_id", unknown)  # the one argument it takes
        CurrentProjectSchedule.objects.update(is_active=False)
        self.assertIn("No schedule is active", self.fails("get_winners_display"))

    def test_it_needs_the_admins_view_permission(self):
        with patch.object(CurrentProjectScheduleAdmin, "has_view_or_change_permission", return_value=False):
            self.assertIn("does not allow you to view", self.fails("get_winners_display"))

    def test_custom_html_too_long_for_one_result_comes_without_its_html(self):
        blocks = [{"id": f"b{n}", "position": "end_of_section", "html": "x" * 20_000} for n in range(5)]
        CurrentProjectSchedule.objects.filter(pk=self.schedule.pk).update(winners_display={"custom_html": blocks})

        data = self.ok("get_winners_display")

        shown = data["display"]["custom_html"]
        self.assertEqual([block["html_length"] for block in shown], [20_000] * 5)
        self.assertFalse(any("html" in block for block in shown))
        self.assertIn("field winners_display", data["notes"][-1]["text"])
        self.assertEqual(self.ok("get_record", {**self.record(), "field": "winners_display"})["format"], "json")

    def record(self) -> dict:
        return {"model": "event.CurrentProjectSchedule", "pk": str(self.schedule.pk)}
