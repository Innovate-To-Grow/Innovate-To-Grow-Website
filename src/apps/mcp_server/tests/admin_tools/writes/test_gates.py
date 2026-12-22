"""Destructive generic writes (``writes.gates``): they stop before saving and ask for an Admin's approval at full
access, are refused below it, and every other write of the same model runs at once."""

from django.apps import apps
from django.test import SimpleTestCase

from apps.authn.models import Member
from apps.cms.models import CMSEmbedAllowedHost, RouteRedirect
from apps.event.models import Event
from apps.mail.models import EmailCampaign
from apps.mcp_server.models import McpApproval, McpCallLog, McpChange
from apps.mcp_server.services.tools.admin.writes import gates
from apps.projects.models import Semester

from ...cms_tools.base import make_page
from ..support import AdminToolTestCase, make_semester


class GateTableTests(SimpleTestCase):
    def test_every_gate_names_a_real_field(self):
        for label, model_gates in gates.GATES.items():
            model = apps.get_model(label)
            for name in {name for gate in model_gates for name in (gate.field, gate.only_if) if name}:
                with self.subTest(model=label, field=name):
                    model._meta.get_field(name)

    def test_only_the_destructive_direction_counts(self):
        self.assertEqual((gates.switched_off(True, False), gates.switched_off(False, True)), (True, False))
        self.assertEqual((gates.switched_off([{"label": "Home"}], []), gates.switched_off([], [])), (True, False))
        self.assertEqual((gates.switched_on(False, True), gates.switched_on(True, False)), (True, False))
        self.assertEqual((gates.grew(7, 30), gates.grew(30, 7), gates.grew(None, 1)), (True, False, True))

    def test_a_new_record_is_checked_against_the_defaults_by_its_on_create_gates_only(self):
        before = gates.before_values(EmailCampaign, None)
        self.assertEqual(gates.tripped(EmailCampaign, before, EmailCampaign(), created=True), [])

        hits = gates.tripped(EmailCampaign, before, EmailCampaign(login_link_validity_days=90), created=True)

        self.assertEqual(
            hits, [{"reason": hits[0]["reason"], "field": "login_link_validity_days", "from": 7, "to": 90}]
        )
        event = Event(registration_open=False, verify_phone=False)
        self.assertEqual(gates.tripped(Event, gates.before_values(Event, None), event, created=True), [])

    def test_changes_compare_the_stored_values(self):
        before = {"verify_phone": True, "registration_open": True, "ticket_login_validity_days": 30}
        before |= {"verify_secondary_email": False, "ticket_login_reusable": True}
        event = Event(verify_phone=False, registration_open=True, ticket_login_validity_days=7)

        hits = gates.tripped(Event, before, event, created=False)

        self.assertEqual([hit["field"] for hit in hits], ["verify_phone"])

    def test_long_values_are_cut_in_the_preview(self):
        hit = gates._shown("x" * 600)
        self.assertEqual((len(hit), hit[-1]), (gates.SHOWN_CHARS + 1, "…"))


class MemberStatusTests(AdminToolTestCase):
    def setUp(self):
        super().setUp()
        self.member = Member.objects.create_user(email="member@example.com", password="pw-Member-123!", is_active=True)
        self.arguments = {"model": "authn.Member", "pk": str(self.member.pk), "values": {"is_active": False}}

    def test_deactivating_an_account_asks_first_and_saves_nothing(self):
        data = self.ok("update_record", self.arguments)

        self.assertEqual(data["status"], "approval_required")
        self.assertEqual(data["reason"], "Changes whether a member account can sign in.")
        change = data["preview"]["changes"][0]
        self.assertEqual((change["field"], change["from"], change["to"]), ("is_active", True, False))
        self.assertEqual((data["preview"]["model"], data["preview"]["pk"]), ("authn.Member", str(self.member.pk)))
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_active)
        self.assertFalse(McpChange.objects.exists())

    def test_it_runs_once_approved_and_reactivating_asks_too(self):
        self.approved("update_record", self.arguments)
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_active)

        data = self.ok("update_record", {**self.arguments, "values": {"is_active": True}})

        self.assertEqual(data["status"], "approval_required")
        self.assertEqual(McpApproval.objects.filter(status=McpApproval.Status.USED).count(), 1)

    def test_other_member_changes_run_at_once(self):
        data = self.ok("update_record", {**self.arguments, "values": {"first_name": "Robin"}})

        self.assertNotIn("status", data)
        self.member.refresh_from_db()
        self.assertEqual((self.member.first_name, self.member.is_active), ("Robin", True))
        self.assertFalse(McpApproval.objects.exists())


class AllowlistAndRedirectTests(AdminToolTestCase):
    def test_adding_an_embed_host_asks_first(self):
        data = self.ok("create_record", {"model": "cms.CMSEmbedAllowedHost", "values": {"hostname": "example.org"}})

        self.assertEqual(data["reason"], "Adds a host to the embed allowlist.")
        self.assertIsNone(data["preview"]["pk"])
        self.assertFalse(CMSEmbedAllowedHost.objects.filter(hostname="example.org").exists())

    def test_a_redirect_is_added_switched_off_and_switching_it_on_asks_first(self):
        make_page("about")
        make_page("contact")
        values = {"source_path": "/team", "destination_path": "/about"}
        created = self.ok("create_record", {"model": "cms.RouteRedirect", "values": values})
        redirect = RouteRedirect.objects.get(pk=created["pk"])
        self.assertFalse(redirect.is_active)
        update = {"model": "cms.RouteRedirect", "pk": str(redirect.pk)}
        self.ok("update_record", {**update, "values": {"destination_path": "/contact"}})  # not live yet

        data = self.ok("update_record", {**update, "values": {"is_active": True}})

        self.assertEqual(data["status"], "approval_required")
        self.assertFalse(RouteRedirect.objects.get(pk=redirect.pk).is_active)
        self.approved("update_record", {**update, "values": {"is_active": True}})
        moved = self.ok("update_record", {**update, "values": {"destination_path": "/about"}})
        self.assertEqual(moved["reason"], "Changes where a live redirect sends visitors.")


class WriteAccessTests(AdminToolTestCase):
    access_level = "write"

    def test_destructive_writes_are_refused_and_the_rest_run(self):
        member = Member.objects.create_user(email="member@example.com", password="pw-Member-123!", is_active=True)
        arguments = {"model": "authn.Member", "pk": str(member.pk), "values": {"is_active": False}}

        message = self.fails("update_record", arguments)

        self.assertIn("Nothing was changed. This change is destructive", message)
        self.assertEqual(McpCallLog.objects.latest("created_at").status, McpCallLog.Status.DENIED)
        semester = make_semester()
        self.assertIn(
            "Publishes",
            self.fails(
                "update_record",
                {"model": "projects.Semester", "pk": str(semester.pk), "values": {"is_published": True}},
            ),
        )
        self.ok("update_record", {"model": "projects.Semester", "pk": str(semester.pk), "values": {"year": 2027}})
        self.assertFalse(Semester.objects.get(pk=semester.pk).is_published)
        self.assertFalse(McpApproval.objects.exists())
