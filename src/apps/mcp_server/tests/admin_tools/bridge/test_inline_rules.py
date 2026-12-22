"""D-1: inline rows keep each inline's own rules (sponsor years and spellings, agenda ordering, the gates, read-only
fields), per-child write rules keep sign-in contacts refused, and describe_model says what each inline allows."""

from apps.cms.models import Sponsor, SponsorAlias, SponsorYear
from apps.event.models import CurrentProjectSchedule, EventAgendaItem
from apps.mcp_server.services.tools.admin.inlines.describe import READ_ONLY

from ..support import AdminToolTestCase


class SponsorInlineTests(AdminToolTestCase):
    access_level = "write"

    def setUp(self):
        super().setUp()
        self.sponsor = Sponsor.objects.create(name="Acme Robotics")
        self.year = SponsorYear.objects.create(sponsor=self.sponsor, year=2025)

    def update(self, inlines) -> dict:
        return {"model": "cms.Sponsor", "pk": str(self.sponsor.pk), "inlines": inlines}

    def test_a_new_sponsor_gets_its_years_and_spellings_in_the_same_save(self):
        inlines = {
            "cms.SponsorYear": [{"values": {"year": 2026}}],
            "cms.SponsorAlias": [{"values": {"spelling": "ACME"}}],
        }

        data = {"model": "cms.Sponsor", "values": {"name": "Acme Labs"}, "inlines": inlines}
        self.assertIn("public site", self.fails("create_record", data))
        self.grant("full")
        _, result = self.approved("create_record", data)

        sponsor = Sponsor.objects.get(pk=result["pk"])
        self.assertEqual([(year.year, year.source) for year in sponsor.years.all()], [(2026, "manual")])
        self.assertEqual(list(sponsor.aliases.values_list("spelling", flat=True)), ["ACME"])

    def test_the_formset_refuses_two_rows_with_one_spelling(self):
        inlines = {"cms.SponsorAlias": [{"values": {"spelling": "Acme Inc"}}, {"values": {"spelling": "ACME, inc."}}]}

        refusal = self.fails("update_record", self.update(inlines))

        self.assertIn("Another row already has this spelling", refusal)
        self.assertFalse(SponsorAlias.objects.exists())

    def test_hiding_a_year_from_the_wall_waits_for_an_approval(self):
        hide = {"cms.SponsorYear": [{"pk": str(self.year.pk), "values": {"is_hidden": True}}]}

        refusal = self.fails("update_record", self.update(hide))

        self.assertIn("Hides a sponsor from a year of the public sponsor wall", refusal)
        self.grant("full")
        preview, _result = self.approved("update_record", self.update(hide))
        self.assertEqual(preview["inline_changes"][0]["field"], "is_hidden")
        self.year.refresh_from_db()
        self.assertTrue(self.year.is_hidden)

    def test_read_only_and_unknown_fields_are_refused(self):
        source = self.update({"cms.SponsorYear": [{"pk": str(self.year.pk), "values": {"source": "sheet"}}]})
        self.assertIn("'source' is read-only in I2G Admin", self.fails("update_record", source))
        unknown = self.update({"cms.SponsorYear": [{"values": {"sponsor": str(self.sponsor.pk), "year": 2027}}]})
        self.assertIn("Fields you can set: year, is_hidden", self.fails("update_record", unknown))

    def test_a_row_equal_to_an_empty_row_is_refused_and_an_unchanged_one_is_reported(self):
        empty = self.update({"cms.SponsorYear": [{"values": {"is_hidden": False}}]})
        self.assertIn("Nothing in it differs from an empty row", self.fails("update_record", empty))
        same = self.update({"cms.SponsorYear": [{"pk": str(self.year.pk), "values": {"year": 2025}}]})

        result = self.ok("update_record", same)

        self.assertIn("cms.SponsorYear rows: nothing changed.", [entry["message"] for entry in result["messages"]])


class AgendaInlineTests(AdminToolTestCase):
    access_level = "write"

    def test_new_agenda_rows_are_appended_after_the_last_one(self):
        schedule = CurrentProjectSchedule.objects.create(name="Spring", is_active=True)
        EventAgendaItem.objects.create(config=schedule, section_type="expo", time_label="1:00", title="Posters")
        row = {"section_type": "expo", "time_label": "2:00", "title": "Demos", "location": "Hall B"}
        inlines = {"event.EventAgendaItem": [{"values": row}]}

        data = {"model": "event.CurrentProjectSchedule", "pk": str(schedule.pk), "inlines": inlines}
        self.assertIn("public site", self.fails("update_record", data))
        self.grant("full")
        self.approved("update_record", data)

        rows = list(schedule.agenda_items.order_by("display_order").values_list("title", "display_order"))
        self.assertEqual(rows, [("Posters", 0), ("Demos", 1)])


class InlineRefusalTests(AdminToolTestCase):
    def setUp(self):
        super().setUp()
        self.sponsor = Sponsor.objects.create(name="Acme Robotics")
        self.year = SponsorYear.objects.create(sponsor=self.sponsor, year=2025)

    def refusal(self, inlines, model="cms.Sponsor", pk=None) -> str:
        arguments = {"model": model, "pk": str(pk or self.sponsor.pk), "inlines": inlines}
        return self.fails("update_record", arguments)

    def test_sign_in_contacts_stay_refused(self):
        contact = {"authn.ContactEmail": [{"values": {"email_address": "new@example.com"}}]}

        refusal = self.refusal(contact, model="authn.Member", pk=self.admin.pk)

        self.assertIn("authn.ContactEmail rows are read-only over MCP; change them in I2G Admin.", refusal)

    def test_malformed_operations_are_refused_before_anything_is_saved(self):
        year = str(self.year.pk)
        cases = {
            "'inlines' must be an object": ["cms.SponsorYear"],
            "Its inlines: cms.SponsorAlias, cms.SponsorYear": {"event.Ticket": []},
            "must be a non-empty list of row operations": {"cms.SponsorYear": {"values": {"year": 2027}}},
            "must be an object with 'values'": {"cms.SponsorYear": ["2027"]},
            "has unknown keys id": {"cms.SponsorYear": [{"id": year, "values": {"year": 2027}}]},
            "deleting a row takes its 'pk' and no 'values'": {"cms.SponsorYear": [{"delete": True}]},
            "'delete' must be true or false": {"cms.SponsorYear": [{"pk": year, "delete": "yes"}]},
            "'pk' must be the row's pk": {"cms.SponsorYear": [{"pk": [year], "values": {"year": 2027}}]},
            "give 'values'": {"cms.SponsorYear": [{"pk": year}]},
            "with pk not-a-pk here": {"cms.SponsorYear": [{"pk": "not-a-pk", "delete": True}]},
            "is named twice": {"cms.SponsorYear": [{"pk": year, "delete": True}, {"pk": year, "values": {"year": 1}}]},
            "new row 1: 'is_hidden' must be true or false": {"cms.SponsorYear": [{"values": {"is_hidden": "no"}}]},
        }
        for expected, inlines in cases.items():
            with self.subTest(expected):
                self.assertIn(expected, self.refusal(inlines))
        self.assertEqual(SponsorYear.objects.count(), 1)

    def test_describe_model_says_what_each_inline_allows(self):
        described = self.ok("describe_model", {"model": "event.Event"})["inlines"]
        notes = {item["model"]: item["note"] for item in described}
        member = self.ok("describe_model", {"model": "authn.Member"})["inlines"]
        feeds = self.ok("describe_model", {"model": "cms.NewsFeedSource"})["inlines"]

        self.assertIn("in 'inlines' under \"event.Ticket\"", notes["event.Ticket"])
        self.assertIn("You may add, change, delete rows here. Deleting a row needs full access", notes["event.Ticket"])
        self.assertEqual({item["note"] for item in member}, {READ_ONLY})
        # Sync logs: nothing to write on the feed's page, but the log has a writable admin of its own.
        self.assertEqual(
            [item["note"] for item in feeds],
            ["Inline rows are read-only here; edit them with create_record/update_record on cms.NewsSyncLog."],
        )
