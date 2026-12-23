from django.apps import apps
from django.contrib.admin.models import CHANGE, LogEntry
from django.core.cache import cache
from django.db import transaction

from apps.authn.models import ContactEmail, ContactPhone
from apps.cms.models import HeaderLink
from apps.event.models import CurrentProject, CurrentProjectSchedule
from apps.event.tests.helpers import make_member
from apps.helpdesk.models import ResponseTemplate, SLATarget, TicketCategory
from apps.mcp_server.services.operations.inventory.registry import inventory

from ..paired.browser import field_inputs, outcome, url
from ..workflows import WorkflowTests


def editable_cases():
    member = make_member()
    sla, _ = SLATarget.objects.get_or_create(
        priority="normal", defaults={"response_minutes": 60, "resolution_minutes": 240}
    )
    email = ContactEmail.objects.get(member=member)
    phone = ContactPhone.objects.create(member=member, phone_number="2025550101", region="1-US")
    project = CurrentProject.objects.create(
        schedule=CurrentProjectSchedule.objects.create(is_active=False), team_number="101"
    )
    return [
        (email, {"subscribe": not email.subscribe, "verified": False}),
        (phone, {"subscribe": not phone.subscribe}),
        (HeaderLink.objects.create(label="Contact", url="/contact"), {"sort_order": 7, "is_active": False}),
        (project, {"is_presenting": not project.is_presenting}),
        (ResponseTemplate.objects.create(name="Thanks", body="Thanks"), {"is_active": False, "order": 5}),
        (sla, {"is_active": not sla.is_active}),
        (TicketCategory.objects.create(name="Clubs"), {"is_active": False, "order": 3}),
    ]


class PairedChangelists(WorkflowTests):
    def test_all_editable_lists(self):
        self.client.force_login(self.admin)
        rows = editable_cases()
        fields = {r.model: set(r.name.split(", ")) for r in inventory() if r.kind == "list edit"}
        self.assertEqual(fields, {obj._meta.label: set(values) for obj, values in rows})
        for obj, values in rows:
            label = obj._meta.label
            with self.subTest(model=label), transaction.atomic():
                cache.clear()
                path = url(apps.get_model(label), "changelist")
                history = LogEntry.objects.filter(user=self.admin, object_id=str(obj.pk), action_flag=CHANGE)
                with transaction.atomic():
                    page = self.client.get(path)
                    fs = page.context_data["cl"].formset
                    data = {**field_inputs(fs.management_form, {}), "_save": "Save"}
                    for form in fs.initial_forms:
                        data.update(field_inputs(form, values if form.instance == obj else {}))
                    result = self.client.post(path, data)
                    self.assertEqual(result.status_code, 302)
                    obj.refresh_from_db()
                    baseline = outcome(obj)
                    self.assertTrue(history.exists())
                    transaction.set_rollback(True)
                cache.clear()
                result = self.apply(label + ".list_edit", rows=[{"pk": str(obj.pk), "values": values}])
                self.assertEqual(result["changed"], 1)
                self.assertTrue(history.exists())
                obj.refresh_from_db()
                self.assertDictEqual(outcome(obj), baseline)
                transaction.set_rollback(True)
