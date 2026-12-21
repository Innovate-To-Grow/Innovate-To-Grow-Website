"""R2-F-06 a: an approval preview names each member account a call changes, by email when it has no name, and tells
only the approving Admin when the call deactivates an Admin (that also ends the account's Admin access, connections
and unused approvals). The AI client's copy of the preview never says who is an Admin."""

from apps.authn.models import Member
from apps.mcp_server.models import McpApproval
from apps.mcp_server.services.tools.admin.bridge.members import ONE_ADMIN
from apps.mcp_server.services.tools.core.approvals import APPROVER_NOTE

from ...helpers import make_admin
from ..support import AdminToolTestCase


def make_member(email, **extra) -> Member:
    return Member.objects.create_user(email=email, password="pw-Member-123!", is_active=True, **extra)


def stored_preview(answer) -> dict:
    """The preview as stored for the decision page (the approving Admin's copy)."""
    return McpApproval.objects.get(pk=answer["approval_id"]).preview


class MemberUpdatePreviewTests(AdminToolTestCase):
    def deactivate(self, member) -> dict:
        arguments = {"model": "authn.Member", "pk": str(member.pk), "values": {"is_active": False}}
        return self.ok("update_record", arguments)

    def test_a_member_without_a_name_is_named_by_email(self):
        answer = self.deactivate(make_member("nameless@example.com"))

        self.assertEqual(answer["preview"]["member"], {"name": None, "email": "nameless@example.com"})
        self.assertNotIn(APPROVER_NOTE, stored_preview(answer))

    def test_deactivating_an_admin_is_flagged_to_the_approver_only(self):
        answer = self.deactivate(make_admin("robin@example.com", first_name="Robin", last_name="Lee"))

        self.assertEqual(answer["preview"]["member"], {"name": "Robin Lee", "email": "robin@example.com"})
        self.assertNotIn(APPROVER_NOTE, answer["preview"])
        self.assertEqual(stored_preview(answer)[APPROVER_NOTE], ONE_ADMIN)


class DeactivateActionPreviewTests(AdminToolTestCase):
    def preview(self, *members) -> dict:
        pks = [str(member.pk) for member in members]
        return self.ok("run_admin_action", {"model": "authn.Member", "action": "deactivate_members", "pks": pks})

    def test_each_account_is_named_and_the_admins_are_flagged_to_the_approver_only(self):
        plain = make_member("sam@example.com", first_name="Sam", last_name="Diaz")
        nameless = make_admin("first-admin@example.com")
        named = make_admin("kim@example.com", first_name="Kim", last_name="Ito")

        answer = self.preview(plain, nameless, named)

        records = {record["pk"]: (record["name"], record["email"]) for record in answer["preview"]["records"]}
        self.assertEqual(records[str(plain.pk)], ("Sam Diaz", "sam@example.com"))
        self.assertEqual(records[str(nameless.pk)], (None, "first-admin@example.com"))
        self.assertNotIn(APPROVER_NOTE, answer["preview"])
        note = stored_preview(answer)[APPROVER_NOTE]
        self.assertIn("first-admin@example.com", note)
        self.assertIn("Kim Ito", note)
        self.assertNotIn("Sam Diaz", note)
        self.assertIn(" are Admins: deactivating an Admin also removes their Admin access", note)

    def test_one_admin_and_no_admin(self):
        one = stored_preview(self.preview(make_admin("kim@example.com", first_name="Kim", last_name="Ito")))
        none = stored_preview(self.preview(make_member("sam@example.com")))

        self.assertTrue(one[APPROVER_NOTE].startswith("Kim Ito is an Admin: deactivating an Admin"))
        self.assertNotIn(APPROVER_NOTE, none)
