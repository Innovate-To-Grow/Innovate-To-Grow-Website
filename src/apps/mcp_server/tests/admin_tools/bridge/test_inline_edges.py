"""D-1 edge cases: rows the page would refuse or silently drop (permissions, the table's row limit, rows the owner
may only view, two tables of one model), and the POST built for fields the usual inlines do not have."""

from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

from django import forms
from django.contrib import admin
from django.test import SimpleTestCase

from apps.event.admin.event.admin import EventAdmin
from apps.event.admin.event.inlines import TicketInline
from apps.event.models import Event, Ticket
from apps.mcp_server.services.tools.admin.inlines import rows
from apps.mcp_server.services.tools.admin.inlines.formsets import InlinePlan, InlineWrite
from apps.mcp_server.services.tools.core import ToolError
from apps.mcp_server.services.tools.core.admin_request import build_admin_request

from ..support import AdminToolTestCase


class TicketForm(forms.ModelForm):
    notify = forms.BooleanField(required=False)

    class Meta:
        model = Ticket
        fields = ("name",)


class DayForm(forms.Form):
    day = forms.DateField(initial=date(2026, 5, 1), show_hidden_initial=True)
    upload = forms.FileField(required=False)


class InlineEdgeTests(AdminToolTestCase):
    def setUp(self):
        super().setUp()
        self.event = Event.objects.create(
            name="Expo", slug="expo", date=date(2026, 5, 1), location="UC Merced", description="Expo day"
        )
        self.ticket = Ticket.objects.create(event=self.event, name="General")

    def call(self, *operations) -> dict:
        return {"model": "event.Event", "pk": str(self.event.pk), "inlines": {"event.Ticket": list(operations)}}

    def names(self) -> list[str]:
        return sorted(self.event.tickets.values_list("name", flat=True))

    def test_what_the_page_would_drop_is_refused(self):
        add = {"values": {"name": "VIP"}}
        cases = (
            ("has_add_permission", add, "add"),
            ("has_change_permission", {"pk": str(self.ticket.pk), "values": {"name": "GA"}}, "change"),
            ("has_delete_permission", {"pk": str(self.ticket.pk), "delete": True}, "delete"),
        )
        for method, operation, verb in cases:
            with self.subTest(verb), patch.object(TicketInline, method, return_value=False):
                refusal = self.fails("update_record", self.call(operation))
                self.assertIn(f"I2G Admin does not allow you to {verb} tickets here.", refusal)
        with patch.object(TicketInline, "max_num", 1):
            refusal = self.fails("update_record", self.call(add))
        self.assertIn("This page holds at most 1 tickets; the call would leave 2.", refusal)
        self.assertEqual(self.names(), ["General"])

    def test_rows_the_owner_may_only_view_stay_as_they_are(self):
        extra = Ticket.objects.create(event=self.event, name="Student")
        with patch.object(TicketInline, "has_change_permission", return_value=False):
            self.ok("update_record", self.call({"values": {"name": "VIP"}}))
            self.approved("update_record", self.call({"pk": str(extra.pk), "delete": True}))

        self.assertEqual(self.names(), ["General", "VIP"])

    def test_two_tables_of_one_model_are_left_to_i2g_admin(self):
        with patch.object(EventAdmin, "inlines", [TicketInline, TicketInline]):
            refusal = self.fails("update_record", self.call({"values": {"name": "VIP"}}))

        self.assertIn("event.Ticket rows are in more than one table of this page", refusal)

    def test_a_plan_that_no_longer_matches_the_page_saves_nothing(self):
        model_admin = admin.site._registry[Event]
        request = build_admin_request(SimpleNamespace(user=self.admin, client_ip=""))
        plan = InlinePlan(writes=[InlineWrite(TicketInline(Event, admin.site), "gone")])

        with self.assertRaisesMessage(ToolError, "The record's inline tables changed while saving"):
            plan.bind(model_admin, request, self.event, change=True)

    def test_describe_model_leaves_out_what_the_owner_may_not_do(self):
        with patch.object(TicketInline, "has_delete_permission", return_value=False):
            inlines = self.ok("describe_model", {"model": "event.Event"})["inlines"]

        note = {item["model"]: item["note"] for item in inlines}["event.Ticket"]
        self.assertIn("You may add, change rows here.", note)
        self.assertNotIn("Deleting a row", note)


class RowDataTests(SimpleTestCase):
    def test_hidden_secret_and_form_only_fields_are_refused(self):
        with self.assertRaisesMessage(ToolError, "row 1: 'password' cannot be written over MCP."):
            rows.checked_values(Ticket, TicketForm(), {"password": "x"}, set(), set(), "row 1")
        with self.assertRaisesMessage(ToolError, "row 1: 'notify' is an option of the inline form"):
            rows.checked_values(Ticket, TicketForm(), {"notify": True}, set(), set(), "row 1")

    def test_a_hidden_initial_copy_is_sent_and_files_are_left_out(self):
        data = rows.row_data(DayForm(), "tickets-0", {}, set())

        self.assertEqual(data, {"initial-tickets-0-day": date(2026, 5, 1), "tickets-0-day": date(2026, 5, 1)})
