"""An access handoff is a single reviewed change, including the loss of the caller's management rights."""

from django.db import transaction

from apps.dynamic_forms.models import DynamicFormAuditEvent, DynamicFormGrant
from apps.dynamic_forms.tests.admin.support import admin_user, form_url
from apps.dynamic_forms.tests.helpers import make_form
from apps.mcp_server.tests.helpers import decide

from ..workflows import EXECUTE, PREVIEW, WorkflowTests, args


class AccessHandoffTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.form = make_form(owner=self.admin)
        self.heir = admin_user("New")
        self.own = str(self.admin.pk)
        self.target = str(self.heir.pk)
        self.params = {
            "pk": str(self.form.pk),
            "member_id": self.target,
            "capabilities": ["manage_access"],
            "other_grants": [{"member_id": self.own, "capabilities": ["edit"]}],
        }

    def state(self):
        rows = DynamicFormGrant.objects.filter(form=self.form).order_by("member_id")
        events = DynamicFormAuditEvent.objects.filter(form=self.form).order_by("action")
        return list(rows.values_list("member_id", "capabilities", "granted_by_id")), list(
            events.values_list("action", "actor_id", "details")
        )

    def test_manager_handoff_same_grants_and_audit_as_access_page(self):
        self.client.force_login(self.admin)
        with transaction.atomic():
            response = self.client.post(
                form_url("access", self.form),
                {
                    "members": [self.own],
                    f"caps_{self.own}": ["edit"],
                    "new_member": self.target,
                    "caps_new": ["manage_access"],
                },
            )
            self.assertEqual(response.status_code, 302)
            expected = self.state()
            transaction.set_rollback(True)
        self.assertEqual(self.apply("forms.access", **self.params)["changed"], 2)
        self.assertEqual(self.state(), expected)
        self.assertTrue(self.fails(PREVIEW, args("forms.grants", pk=str(self.form.pk))))

    def test_duplicate_rows_and_loss_of_last_active_manager_refused(self):
        initial = self.state()
        self.assertIn(
            "only once", self.refused("forms.access", **dict(self.params, other_grants=self.params["other_grants"] * 2))
        )
        self.assertIn("At least one active", self.refused("forms.access", **dict(self.params, capabilities=["edit"])))
        call = args("forms.access", **self.params)
        decide(self.ok(EXECUTE, call), self.admin)
        type(self.heir).objects.filter(pk=self.heir.pk).update(is_active=False)
        self.assertIn("Choose an active Admin", self.fails(EXECUTE, call))
        self.assertEqual(initial, self.state())
