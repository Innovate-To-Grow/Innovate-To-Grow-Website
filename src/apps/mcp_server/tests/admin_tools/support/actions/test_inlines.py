"""Compare every editable inline to the signed-in parent's formset and its save_related side effects."""

from uuid import uuid4

from django.apps import apps
from django.core.cache import cache
from django.db import transaction

from apps.cms.models import EventArchive, Sponsor, SponsorAlias
from apps.core.models import GmailApiProviderConfig, MicrosoftGraphProviderConfig
from apps.event.models import CurrentProjectSchedule
from apps.event.tests.helpers import make_event, make_member
from apps.mcp_server.services.operations.inventory.registry import inventory

from .. import make_semester
from ..paired.browser import outcome, submit
from ..workflows import WorkflowTests


def cases():
    event = make_event()
    member = make_member()
    sponsor = Sponsor.objects.create(name="Sample")
    SponsorAlias.objects.create(sponsor=sponsor, spelling="Existing")
    return {
        "authn.ContactEmail": (
            member,
            {"email_address": "new@example.org", "email_type": "secondary", "verified": True},
            {"subscribe": False},
        ),
        "authn.ContactPhone": (
            member,
            {"phone_number": "2025550156", "region": "1-US", "subscribe": False},
            {"subscribe": True},
        ),
        "event.Ticket": (event, {"name": "VIP", "order": 1}, {"name": "Speaker"}),
        "event.Question": (event, {"text": "Dinner?", "order": 1}, {"is_required": True}),
        "event.EventAgendaItem": (
            CurrentProjectSchedule.objects.create(name="Annual event", is_active=False),
            {"section_type": "expo", "title": "Doors", "time_label": "10 am", "display_order": 0},
            {"title": "Welcome"},
        ),
        "projects.Project": (make_semester(), {"project_title": "Water"}, {"project_title": "Water safety"}),
        "cms.EventArchiveClass": (
            EventArchive.objects.create(year=2033, season=1, title="New archive"),
            {
                "code": "LAB",
                "label": "Labs",
                "start_time": "1:00",
                "slot_minutes": 30,
                "order_count": 2,
                "track_labels": "Science\nEngineering",
                "display_order": 0,
            },
            {"slot_minutes": 25},
        ),
        "cms.SponsorAlias": (sponsor, {"spelling": "Sample Incorporated"}, {"spelling": "Sample Inc"}),
        "cms.SponsorYear": (sponsor, {"year": 2025}, {"year": 2026}),
        "core.GmailApiSubject": (
            GmailApiProviderConfig.objects.create(name="Campus", is_active=False),
            {"subject": "News@example.org"},
            {"subject": "events@example.org"},
        ),
        "core.MicrosoftGraphMailboxScope": (
            MicrosoftGraphProviderConfig.objects.create(
                name="Graph", is_active=False, tenant_id=str(uuid4()), client_id=str(uuid4())
            ),
            {"mailbox": "news@example.org", "permission": "send"},
            {"mailbox": "events@example.org"},
        ),
    }


class PairedInlines(WorkflowTests):
    def compare(self, parent, child):
        rows = apps.get_model(child["model"]).objects
        before = list(rows.values_list("pk", flat=True))

        def result():
            if child["operation"] == "create":
                return rows.exclude(pk__in=before).get()
            return rows.filter(pk=child["pk"]).first()

        def state():
            obj = result()
            return rows.count(), outcome(obj) if obj else None

        with transaction.atomic():
            response = submit(self.client, type(parent), parent.pk, {}, child=child)
            self.assertEqual(response.status_code, 302, getattr(response, "context_data", {}).get("errors"))
            baseline = state()
            transaction.set_rollback(True)
        cache.clear()
        label = parent._meta.label
        edit = {key: value for key, value in child.items() if key in {"values", "pk"}}
        if child["operation"] == "delete":
            edit["delete"] = True
        data = {"pk": str(parent.pk), "values": {}, "inlines": {child["model"]: [edit]}}
        if label.startswith("core."):
            self.apply(label + ".change", **data)
        elif label == "authn.Member":
            self.apply("member.contacts", **data)
        elif edit.get("delete") or label == "cms.Sponsor":
            self.approved("update_record", {"model": label, **data})
        else:
            self.assertIn("pk", self.ok("update_record", {"model": label, **data}))
        self.assertEqual(state(), baseline)
        return result()

    def test_all_add_update_delete_cycles(self):
        self.opt_in()
        self.client.force_login(self.admin)
        inputs = cases()
        expected = {row.name.split()[0] for row in inventory() if row.kind == "inline" and "add" in row.name}
        self.assertSetEqual(set(inputs), expected)
        for label, (parent, add, change) in inputs.items():
            with self.subTest(model=label), transaction.atomic():
                cache.clear()
                saved = self.compare(parent, {"model": label, "operation": "create", "values": add})
                data = {"model": label, "pk": str(saved.pk)}
                self.compare(parent, {**data, "operation": "update", "values": change})
                self.assertIsNone(self.compare(parent, {**data, "operation": "delete"}))
                transaction.set_rollback(True)

    def test_inline_eligibility_needs_a_writable_formset_and_write_grant(self):
        models = {x["model"]: x["effective_permissions"] for x in self.ok("list_models")["models"]}
        for label, expected in [("projects.Semester", True), ("mail.SmsCampaign", False), ("projects.Project", False)]:
            with self.subTest(model=label):
                self.assertIs(models[label]["inline_writes"], expected)
                data = self.ok("describe_model", {"model": label})
                self.assertIs(data["effective_permissions"]["inline_writes"], expected)
        self.grant("write")
        data = self.ok("describe_model", {"model": "projects.Semester"})
        self.assertTrue(data["effective_permissions"]["inline_writes"])
        self.grant("read")
        self.assertFalse(
            self.ok("describe_model", {"model": "projects.Semester"})["effective_permissions"]["inline_writes"]
        )
        self.assertTrue(self.ok("describe_admin_capability", {"operation": "update_record"})["conditional_approval"])

    def test_inline_cap_is_combined_and_validated_before_any_save(self):
        event = make_event()
        groups = {"event.Question": [{"values": {"text": "A?"}}] * 51, "event.Ticket": [{"values": {"name": "B"}}] * 50}
        request = {"model": "event.Event", "pk": str(event.pk), "inlines": groups}
        self.assertIn("at most 100", self.fails("update_record", request))
        self.assertFalse(event.questions.exists())
        self.assertFalse(event.tickets.exists())

    def test_phone_verification_is_offered_only_for_turning_it_off(self):
        member = make_member()
        params = {"model": "authn.Member", "pk": str(member.pk)}
        phone = member.contact_phones.create(phone_number="2025550178", region="1-US")

        def inline(tool):
            return next(item for item in self.ok(tool, params)["inlines"] if item["model"] == "authn.ContactPhone")

        self.assertNotIn("verified", inline("describe_model")["create_fields"])
        self.assertNotIn("verified", inline("get_record")["rows"][0]["editable_fields"])
        row = {"pk": str(phone.pk), "values": {"verified": True}}
        self.assertIn(
            "not an editable", self.refused("member.contacts", pk=params["pk"], inlines={"authn.ContactPhone": [row]})
        )
        phone.verified = True
        phone.save()
        self.assertIn("verified", inline("get_record")["rows"][0]["editable_fields"])
