"""R2-F-06 a: an approval preview names each member account a call changes, by email when it has no name.

Deactivating an Admin never reaches a preview: D-15 refuses it first (``members.admin_accounts``; its own tests are in
``dedicated_tools/members/test_admin_accounts.py``). The note only the approving Admin would see in that case
(``bridge.members``: what deactivating an Admin costs) stays as a second line of defence and is tested directly."""

from apps.authn.models import Member
from apps.mcp_server.models import McpApproval
from apps.mcp_server.services.tools.admin.bridge.members import ONE_ADMIN, action_review, update_review
from apps.mcp_server.services.tools.core.approvals import APPROVER_NOTE
from apps.mcp_server.services.tools.members.admin_accounts import DEACTIVATE

from ...helpers import make_admin
from ..support import AdminToolTestCase


def make_member(email, **extra) -> Member:
    return Member.objects.create_user(email=email, password="pw-Member-123!", is_active=True, **extra)


def stored_preview(answer) -> dict:
    """The preview as stored for the decision page (the approving Admin's copy)."""
    return McpApproval.objects.get(pk=answer["approval_id"]).preview


def deactivation(member) -> dict:
    return {"model": "authn.Member", "pk": str(member.pk), "values": {"is_active": False}}


def deactivate_action(*members) -> dict:
    return {"model": "authn.Member", "action": "deactivate_members", "pks": [str(member.pk) for member in members]}


class MemberUpdatePreviewTests(AdminToolTestCase):
    def test_a_member_without_a_name_is_named_by_email(self):
        answer = self.ok("update_record", deactivation(make_member("nameless@example.com")))

        self.assertEqual(answer["preview"]["member"], {"name": None, "email": "nameless@example.com"})
        self.assertNotIn(APPROVER_NOTE, stored_preview(answer))

    def test_a_member_is_named_and_an_admin_is_refused_before_any_preview(self):
        robin = make_member("robin@example.com", first_name="Robin", last_name="Lee")
        answer = self.ok("update_record", deactivation(robin))
        self.assertEqual(answer["preview"]["member"], {"name": "Robin Lee", "email": "robin@example.com"})

        admin = make_admin("kim@example.com", first_name="Kim", last_name="Ito")
        self.assertIn("Kim Ito is an Admin. " + DEACTIVATE, self.fails("update_record", deactivation(admin)))
        self.assertEqual(McpApproval.objects.count(), 1)  # Robin's request only


class DeactivateActionPreviewTests(AdminToolTestCase):
    def test_each_account_is_named_and_none_is_flagged(self):
        plain = make_member("sam@example.com", first_name="Sam", last_name="Diaz")
        nameless = make_member("nameless@example.com")

        answer = self.ok("run_admin_action", deactivate_action(plain, nameless))

        records = {record["pk"]: (record["name"], record["email"]) for record in answer["preview"]["records"]}
        self.assertEqual(records[str(plain.pk)], ("Sam Diaz", "sam@example.com"))
        self.assertEqual(records[str(nameless.pk)], (None, "nameless@example.com"))
        self.assertNotIn(APPROVER_NOTE, stored_preview(answer))

    def test_a_selection_holding_admins_is_refused_before_any_preview(self):
        plain = make_member("sam@example.com", first_name="Sam", last_name="Diaz")
        admins = make_admin("first-admin@example.com"), make_admin("kim@example.com", first_name="Kim", last_name="Ito")

        message = self.fails("run_admin_action", deactivate_action(plain, *admins))

        self.assertIn(" are Admins. " + DEACTIVATE, message)
        self.assertIn("first-admin@example.com", message)
        self.assertIn("Kim Ito", message)
        self.assertNotIn("Sam Diaz", message)
        self.assertFalse(McpApproval.objects.exists())


class ApproverNoteTests(AdminToolTestCase):
    """The approving Admin's note, should a request to deactivate an Admin ever reach the decision page."""

    def test_an_update_that_deactivates_an_admin(self):
        admin = make_admin("robin@example.com", first_name="Robin", last_name="Lee")
        off = [{"reason": "Changes whether a member account can sign in", "field": "is_active", "to": False}]

        review = update_review(Member, admin, off)

        self.assertEqual(review["member"], {"name": "Robin Lee", "email": "robin@example.com"})
        self.assertEqual(review[APPROVER_NOTE], ONE_ADMIN)
        self.assertNotIn(APPROVER_NOTE, update_review(Member, admin, [{**off[0], "to": True}]))
        self.assertNotIn(APPROVER_NOTE, update_review(Member, make_member("sam@example.com"), off))

    def test_the_deactivate_action_names_the_admins(self):
        plain = make_member("sam@example.com", first_name="Sam", last_name="Diaz")
        nameless = make_admin("first-admin@example.com")
        named = make_admin("kim@example.com", first_name="Kim", last_name="Ito")

        note = action_review(Member, "deactivate_members", [plain, nameless, named])[APPROVER_NOTE]

        self.assertIn("first-admin@example.com", note)
        self.assertIn("Kim Ito", note)
        self.assertNotIn("Sam Diaz", note)
        self.assertIn(" are Admins: deactivating an Admin also removes their Admin access", note)
        one = action_review(Member, "deactivate_members", [named])[APPROVER_NOTE]
        self.assertTrue(one.startswith("Kim Ito is an Admin: deactivating an Admin"))
        self.assertEqual(action_review(Member, "deactivate_members", [plain]), {})
        self.assertEqual(action_review(Member, "activate_members", [named]), {})
