"""D-8: a generic write that starts an outbound sync through the apps' own signals (the event's registration sheet,
the member sheet, the Amplify redirect rules) says so in its result and its call log, and counts as partly
reversible. A write that starts none stays fully reversible."""

from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock

from django.test import override_settings

from apps.authn.models import Member, MemberSheetSyncConfig
from apps.cms.models import RouteRedirect
from apps.event.models import Event, EventRegistration, Ticket
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.tools.core.admin_request import build_admin_request, collected_messages
from apps.mcp_server.services.tools.sheets import write_syncs

from ...cms_tools.base import make_page
from ..support import AdminToolTestCase

AMPLIFY_ON = {"AMPLIFY_APP_ID": "app-test", "BACKGROUND_JOBS_ENABLED": True}


def make_event(**extra) -> Event:
    day = date(2026, 5, 1)
    return Event.objects.create(
        name="Expo", slug="expo", date=day, end_date=day, location="UC Merced", description="Expo day", **extra
    )


class WriteSyncNoteTests(AdminToolTestCase):
    access_level = "write"

    def update(self, model: str, obj, **arguments) -> list[str]:
        result = self.ok("update_record", {"model": model, "pk": str(obj.pk), **arguments})
        return [entry["message"] for entry in result["messages"]]

    def last_call(self) -> McpCallLog:
        return McpCallLog.objects.filter(tool="update_record").latest("created_at")

    def test_an_event_with_a_registration_sheet_names_the_sheet_rewrite(self):
        event = make_event(registration_sheet_id="sheet-registrations")

        messages = self.update("event.Event", event, values={"description": "Doors open at noon"})

        self.assertIn(write_syncs.REGISTRATION_SHEET, messages)
        call = self.last_call()
        self.assertIn(write_syncs.REGISTRATION_SHEET, call.side_effects)
        self.assertEqual(call.reversibility, McpCallLog.Reversibility.PARTIAL)

    def test_a_ticket_row_of_that_event_names_it_too(self):
        event = make_event(registration_sheet_id="sheet-registrations")

        messages = self.update("event.Event", event, inlines={"event.Ticket": [{"values": {"name": "VIP"}}]})

        self.assertIn(write_syncs.REGISTRATION_SHEET, messages)

    def test_a_write_that_starts_no_sync_stays_fully_reversible(self):
        event = make_event()

        messages = self.update("event.Event", event, values={"description": "Doors open at noon"})

        self.assertFalse([message for message in messages if "Google Sheet" in message])
        call = self.last_call()
        self.assertEqual((call.side_effects, call.reversibility), ("", McpCallLog.Reversibility.FULL))

    def test_member_edits_name_the_member_sheet_only_while_its_auto_sync_is_on(self):
        member = Member.objects.create_user(email="sam@example.com", password="pw-Member-123!", first_name="Sam")
        self.assertNotIn(write_syncs.MEMBER_SHEET, self.update("authn.Member", member, values={"first_name": "Sammy"}))
        MemberSheetSyncConfig.objects.create(is_enabled=True, google_sheet_id="sheet-members", auto_sync_enabled=True)

        messages = self.update("authn.Member", member, values={"first_name": "Samuel"})

        self.assertIn(write_syncs.MEMBER_SHEET, messages)
        self.assertIn(write_syncs.MEMBER_SHEET, self.last_call().side_effects)

    @override_settings(**AMPLIFY_ON)
    def test_editing_a_live_redirect_names_the_amplify_push(self):
        make_page("about")
        redirect = RouteRedirect.objects.create(source_path="/team", destination_path="/about", is_active=True)

        messages = self.update("cms.RouteRedirect", redirect, values={"notes": "Old team page"})

        self.assertIn(write_syncs.AMPLIFY, messages)


class DeleteSyncNoteTests(AdminToolTestCase):
    """delete_record names the syncs its delete starts, for the cascaded rows too."""

    def delete(self, model: str, obj) -> list[str]:
        _preview, result = self.approved("delete_record", {"model": model, "pk": str(obj.pk)})
        return [entry["message"] for entry in result["messages"]]

    def setUp(self):
        super().setUp()
        event = make_event(registration_sheet_id="sheet-registrations")
        self.member = Member.objects.create_user(email="sam@example.com", password="pw-Member-123!", first_name="Sam")
        ticket = Ticket.objects.create(event=event, name="VIP")
        self.registration = EventRegistration.objects.create(member=self.member, event=event, ticket=ticket)

    def test_deleting_a_registration_names_the_sheet_rewrite(self):
        self.assertIn(write_syncs.REGISTRATION_SHEET, self.delete("event.EventRegistration", self.registration))
        call = McpCallLog.objects.filter(tool="delete_record").latest("created_at")
        self.assertIn(write_syncs.REGISTRATION_SHEET, call.side_effects)

    def test_deleting_a_member_names_both_sheets_its_cascade_rewrites(self):
        MemberSheetSyncConfig.objects.create(is_enabled=True, google_sheet_id="sheet-members", auto_sync_enabled=True)

        messages = self.delete("authn.Member", self.member)

        self.assertIn(write_syncs.REGISTRATION_SHEET, messages)
        self.assertIn(write_syncs.MEMBER_SHEET, messages)


class RedirectRuleTests(AdminToolTestCase):
    """The Amplify note follows the redirect signal's own test: live now, live before, or managed at the edge."""

    def notes(self, redirect, *, was_live=False, deleted=False) -> tuple[list, list]:
        ctx = Mock()
        request = build_admin_request(SimpleNamespace(user=self.admin, client_ip=""))
        notes = write_syncs.note_write_syncs(ctx, request, [redirect], was_live=was_live, deleted=deleted)
        return notes, [entry["message"] for entry in collected_messages(request)]

    @override_settings(**AMPLIFY_ON)
    def test_only_a_redirect_the_hosting_knows_is_pushed(self):
        quiet = RouteRedirect(source_path="/old", destination_path="/new", is_active=False)
        self.assertEqual(self.notes(quiet), ([], []))
        self.assertEqual(self.notes(quiet, was_live=True), ([write_syncs.AMPLIFY], [write_syncs.AMPLIFY]))
        managed = RouteRedirect(source_path="/old", destination_path="/new", is_active=False, edge_rule_managed=True)
        self.assertEqual(self.notes(managed)[0], [write_syncs.AMPLIFY])
        # No signal pushes the rules when a redirect is deleted.
        self.assertEqual(self.notes(managed, was_live=True, deleted=True), ([], []))

    @override_settings(AMPLIFY_APP_ID="", BACKGROUND_JOBS_ENABLED=True)
    def test_nothing_is_pushed_without_amplify(self):
        live = RouteRedirect(source_path="/old", destination_path="/new", is_active=True)
        self.assertEqual(self.notes(live), ([], []))
