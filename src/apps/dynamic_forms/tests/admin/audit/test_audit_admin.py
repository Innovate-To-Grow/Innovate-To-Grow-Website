"""The audit log: read-only, and only events of forms where the user manages access."""

from apps.dynamic_forms.constants import AuditAction
from apps.dynamic_forms.models import DynamicFormAuditEvent
from apps.dynamic_forms.services.lifecycle import record
from apps.dynamic_forms.tests.helpers import make_form

from ..support import AdminCase, admin_user, grant

LIST = "/admin/dynamic_forms/dynamicformauditevent/"


class AuditAdminTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.mine = make_form(owner=self.owner, title="Mine")
        self.theirs = make_form(owner=admin_user("Tom"), title="Theirs")
        self.event = record(AuditAction.FORM_UPDATED, actor=self.owner, form=self.mine, details={"changed": ["title"]})
        self.hidden = record(AuditAction.FORM_UPDATED, actor=None, form=self.theirs, details={"changed": ["slug"]})

    def listed(self):
        page = self.client.get(LIST)
        self.assertEqual(page.status_code, 200)
        return {obj.pk for obj in page.context["cl"].result_list}

    def test_only_managed_forms(self):
        listed = self.listed()
        self.assertIn(self.event.pk, listed)
        self.assertNotIn(self.hidden.pk, listed)
        self.assertEqual(self.client.get(f"{LIST}{self.hidden.pk}/change/").status_code, 302)
        page = self.client.get(f"{LIST}{self.event.pk}/change/")
        self.assertContains(page, "changed: title")
        self.assertNotContains(page, 'name="details"')

    def test_other_capabilities_do_not_open_the_log(self):
        self.login(grant(self.mine, admin_user("Uli"), "edit", "publish", "view_responses"))
        self.assertEqual(self.listed(), set())

    def test_read_only(self):
        self.assertEqual(self.client.get(f"{LIST}add/").status_code, 403)
        response = self.client.post(f"{LIST}{self.event.pk}/change/", {"action": "x"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.post(f"{LIST}{self.event.pk}/delete/", {"post": "yes"}).status_code, 403)
        self.assertTrue(DynamicFormAuditEvent.objects.filter(pk=self.event.pk).exists())
        page = self.client.get(LIST)
        self.assertNotContains(page, 'name="action"')

    def test_columns(self):
        page = self.client.get(LIST)
        self.assertContains(page, "Form updated")
        self.assertContains(page, "Mine")
        self.assertContains(page, "Olivia Tester")
