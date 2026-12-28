"""Active Admin removals follow the MemberAdmin lockout rules and always require typing."""

from urllib.parse import urlsplit

from django.test import override_settings

from apps.authn.models import Member
from apps.mcp_server.models import McpApproval
from apps.mcp_server.tests.admin_tools.support import AdminToolTestCase
from apps.mcp_server.tests.helpers import decide, make_admin


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class AdminAccountTests(AdminToolTestCase):
    def setUp(self):
        super().setUp()
        self.other = make_admin("other.admin@example.com", first_name="Grace", last_name="Hopper")
        self.member = Member.objects.create_user(email="member@example.com", is_active=True)
        self.client.force_login(self.admin)

    def update(self, member, values):
        return {"model": "authn.Member", "pk": str(member.pk), "values": values}

    def action(self, name, *members):
        return {"model": "authn.Member", "action": name, "pks": [str(member.pk) for member in members]}

    def typed_replay(self, tool, arguments):
        request = self.ok(tool, arguments)
        self.assertTrue(request["preview"]["removes_admin_access"])
        path = urlsplit(request["approval_url"]).path
        self.client.post(path, {"decision": "approve", "confirmation_word": "wrong"})
        row = McpApproval.objects.get(pk=request["approval_id"])
        self.assertEqual(row.status, McpApproval.Status.PENDING)
        self.client.post(path, {"decision": "approve", "confirmation_word": "approve"})
        row.refresh_from_db()
        self.assertEqual(row.status, McpApproval.Status.APPROVED)
        self.assertTrue(Member.objects.get(pk=self.other.pk).is_active)
        self.ok(tool, arguments)
        row.refresh_from_db()
        self.assertEqual(row.status, McpApproval.Status.USED)

    def test_deactivating_another_admin_requires_typed_approval(self):
        self.typed_replay("update_record", self.update(self.other, {"is_active": False}))
        self.other.refresh_from_db()
        self.assertFalse(self.other.is_active)
        self.assertFalse(self.other.is_staff)

    def test_write_access_may_not_deactivate_another_admin(self):
        self.grant("write")
        self.assertIn("full connection", self.fails("update_record", self.update(self.other, {"is_active": False})))
        self.assertFalse(McpApproval.objects.exists())

    def test_other_edits_and_ordinary_member_deactivation_keep_their_existing_flow(self):
        renamed = self.ok("update_record", self.update(self.other, {"first_name": "Ada"}))
        self.assertEqual(renamed["record"]["first_name"], "Ada")
        asked = self.ok("update_record", self.update(self.member, {"is_active": False}))
        self.assertNotIn("removes_admin_access", asked["preview"])

    def test_bulk_deactivate_and_delete_are_both_reviewed(self):
        self.typed_replay("run_admin_action", self.action("deactivate_members", self.member, self.other))
        self.assertFalse(Member.objects.filter(pk__in=[self.member.pk, self.other.pk], is_active=True).exists())
        self.other = make_admin("delete.admin@example.com")
        self.typed_replay("run_admin_action", self.action("delete_selected", self.other))
        self.assertFalse(Member.objects.filter(pk=self.other.pk).exists())

    def test_deleting_another_admin_requires_typed_approval(self):
        self.typed_replay("delete_record", {"model": "authn.Member", "pk": str(self.other.pk)})
        self.assertFalse(Member.objects.filter(pk=self.other.pk).exists())

    def test_bulk_and_single_member_actions_protect_the_callers_own_admin_account(self):
        for action in ("deactivate_members", "delete_selected"):
            self.assertIn("your own Admin account", self.fails("run_admin_action", self.action(action, self.admin)))
        self.assertIn("read-only", self.fails("update_record", self.update(self.admin, {"is_active": False})))
        self.assertIn(
            "your own Admin account", self.fails("delete_record", {"model": "authn.Member", "pk": str(self.admin.pk)})
        )
        self.assertFalse(McpApproval.objects.exists())

    def test_approval_for_ordinary_member_cannot_remove_an_admin(self):
        arguments = self.update(self.member, {"is_active": False})
        decide(self.ok("update_record", arguments), self.admin)
        Member.objects.filter(pk=self.member.pk).update(is_staff=True)
        self.assertIn("reviewed data changed", self.fails("update_record", arguments).lower())
        self.assertTrue(Member.objects.get(pk=self.member.pk).is_active)
