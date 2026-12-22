"""D-15 (R2-F-06): no MCP call deactivates or deletes an active Admin's account. Deactivating one also removes the Admin
access for good, which no MCP tool may change, so it is refused before any approval is requested, at every level."""

from apps.authn.models import Member
from apps.mcp_server.models import McpApproval, McpCallLog, McpChange
from apps.mcp_server.services.tools.members.admin_accounts import DEACTIVATE, DELETE, refuse_admins
from apps.mcp_server.tests.admin_tools.support import AdminToolTestCase, make_semester
from apps.mcp_server.tests.helpers import make_admin
from apps.projects.models import Semester


class AdminAccountTests(AdminToolTestCase):
    def setUp(self):
        super().setUp()
        self.other = make_admin("other.admin@example.com", first_name="Grace", last_name="Hopper")
        self.member = Member.objects.create_user(email="member@example.com", password="pw-Member-123!", is_active=True)

    def update(self, member, values):
        return {"model": "authn.Member", "pk": str(member.pk), "values": values}

    def assert_refused(self, message, rule=DEACTIVATE):
        self.assertIn(rule, message)
        self.assertTrue(message.startswith("Nothing was changed: Grace Hopper is an Admin."), message)
        self.assertFalse(McpApproval.objects.exists())
        self.assertFalse(McpChange.objects.exists())
        self.assertEqual(McpCallLog.objects.latest("created_at").status, McpCallLog.Status.DENIED)
        self.other.refresh_from_db()
        self.assertEqual((self.other.is_active, self.other.is_staff), (True, True))

    def test_deactivating_an_admin_is_refused_before_any_approval(self):
        self.assert_refused(self.fails("update_record", self.update(self.other, {"is_active": False})))

    def test_it_is_refused_at_write_with_the_same_words(self):
        self.grant("write")
        self.assert_refused(self.fails("update_record", self.update(self.other, {"is_active": False})))

    def test_other_changes_to_an_admin_and_deactivating_a_member_still_work(self):
        renamed = self.ok("update_record", self.update(self.other, {"first_name": "Ada"}))
        self.assertEqual(renamed["record"]["first_name"], "Ada")

        asked = self.ok("update_record", self.update(self.member, {"is_active": False}))
        self.assertEqual(asked["status"], "approval_required")

    def test_the_deactivate_action_refuses_a_selection_holding_an_admin(self):
        arguments = {"model": "authn.Member", "action": "deactivate_members", "pks": [str(self.member.pk)]}
        message = self.fails("run_admin_action", {**arguments, "pks": [str(self.member.pk), str(self.other.pk)]})

        self.assert_refused(message)
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_active)
        self.assertEqual(self.ok("run_admin_action", arguments)["status"], "approval_required")

    def test_activating_admins_is_not_refused(self):
        arguments = {"model": "authn.Member", "action": "activate_members", "pks": [str(self.other.pk)]}

        self.assertEqual(self.ok("run_admin_action", arguments)["status"], "approval_required")

    def test_deleting_an_admin_is_refused_and_a_member_asks_first(self):
        self.assert_refused(self.fails("delete_record", {"model": "authn.Member", "pk": str(self.other.pk)}), DELETE)

        asked = self.ok("delete_record", {"model": "authn.Member", "pk": str(self.member.pk)})
        self.assertEqual(asked["status"], "approval_required")

    def test_an_approval_given_earlier_cannot_be_used_either(self):
        # An approval stored before this rule (or for an account made an Admin since) still meets the refusal.
        arguments = self.update(self.member, {"is_active": False})
        self.ok("update_record", arguments)
        McpApproval.objects.update(status=McpApproval.Status.APPROVED, decided_by=self.admin)
        Member.objects.filter(pk=self.member.pk).update(is_staff=True)

        message = self.fails("update_record", arguments)

        self.assertIn(DEACTIVATE, message)
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_active)


class RefusalNamesTests(AdminToolTestCase):
    def test_several_admins_are_named_by_name_or_email_and_other_models_pass(self):
        first = make_admin("first.admin@example.com")
        second = make_admin("second.admin@example.com", first_name="Linus")
        inactive = make_admin("inactive.admin@example.com")
        Member.objects.filter(pk=inactive.pk).update(is_active=False)  # an older release left it an Admin

        with self.assertRaisesMessage(Exception, "are Admins.") as refused:
            refuse_admins(Member, [first.pk, second.pk, inactive.pk])

        self.assertIn("first.admin@example.com", str(refused.exception))
        self.assertIn("Linus", str(refused.exception))
        self.assertNotIn("inactive.admin", str(refused.exception))
        refuse_admins(Semester, [make_semester().pk])  # not the member model: nothing to refuse
