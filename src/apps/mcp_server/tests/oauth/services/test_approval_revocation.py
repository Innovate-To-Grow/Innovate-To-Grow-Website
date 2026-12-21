"""R2-F-10: an approval counts only while the Admin who gave it is still an active Admin.

Deactivating or demoting them (a save, or a Members bulk action) ends every approval they gave that no call has used
yet, and the next call says why it asks again. A used approval and another Admin's are left alone. However the account
lost its access, an approval whose Admin is no longer an active one is never used.
"""

from datetime import timedelta

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.authn.models import Member
from apps.mcp_server.models import McpApproval
from apps.mcp_server.services.tools.core import ToolError, approvals
from apps.mcp_server.tests.helpers import McpTestClient, decide, make_admin, make_connection, make_token
from apps.mcp_server.tests.protocol.runner.tools import registered

MEMBERS = reverse("admin:authn_member_changelist")
EVE = {"name": "Eve"}


class ApproverLosesAdminTest(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_admin("owner@example.com", first_name="Ada")
        self.approver = make_admin("approver@example.com")
        self.mcp = McpTestClient(make_token(make_connection(self.owner)))
        tools = registered()
        tools.__enter__()
        self.addCleanup(tools.__exit__, None, None, None)

    def destroy(self, arguments=EVE) -> dict:
        data, is_error = self.mcp.call_json("destroy", arguments)
        self.assertFalse(is_error, data)
        return data

    def approve(self, arguments=EVE, by=None) -> McpApproval:
        return decide(self.destroy(arguments), by or self.approver)

    def assert_asks_again(self, why: str):
        """The approved call is asked for anew, says why, and still changes nothing."""
        answer = self.destroy()
        self.assertEqual(answer["status"], "approval_required")
        self.assertTrue(answer["next_step"].startswith(why), answer["next_step"])
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.first_name, "Ada")

    def assert_ended(self, approval):
        approval.refresh_from_db()
        self.assertEqual(approval.status, McpApproval.Status.APPROVED)  # unused, and it lapsed: never usable again
        self.assertLessEqual(approval.expires_at, timezone.now())

    def test_deactivating_the_approver(self):
        approval = self.approve()
        self.approver.is_active = False
        self.approver.save()

        self.assert_ended(approval)
        self.assert_asks_again(approvals.APPROVER_GONE)

    def test_removing_the_approvers_admin_access(self):
        approval = self.approve()
        self.approver.is_staff = False
        self.approver.save()

        self.assert_ended(approval)
        self.assert_asks_again(approvals.APPROVER_GONE)

    def test_the_members_bulk_deactivate_action(self):
        approval = self.approve()
        self.client.force_login(self.owner)

        self.client.post(MEMBERS, {"action": "deactivate_members", "_selected_action": [self.approver.pk]})

        self.assertFalse(Member.objects.get(pk=self.approver.pk).is_active)
        self.assert_ended(approval)

    def test_a_used_approval_and_another_admins_stay_as_they_are(self):
        used = self.approve({"name": "Bea"})
        self.destroy({"name": "Bea"})
        other = self.approve(by=make_admin("other@example.com"))
        self.approver.is_active = False
        self.approver.save()

        used.refresh_from_db()
        self.assertEqual(used.status, McpApproval.Status.USED)
        self.assertEqual(self.destroy(), {"renamed": "Eve"})
        other.refresh_from_db()
        self.assertEqual(other.status, McpApproval.Status.USED)

    def test_an_approver_who_lost_access_without_a_save_is_never_used(self):
        approval = self.approve()
        Member.objects.filter(pk=self.approver.pk).update(is_staff=False)  # no signal: nothing ended the approval

        with self.assertRaisesMessage(ToolError, approvals.USED_UP):
            approvals.claim(approval, None)
        self.assert_asks_again(approvals.APPROVER_GONE)

    def test_an_approval_nobody_used_in_time_says_it_lapsed(self):
        approval = self.approve()
        McpApproval.objects.filter(pk=approval.pk).update(expires_at=timezone.now() - timedelta(seconds=1))

        self.assert_asks_again(approvals.LAPSED)


class ApproverNoteTest(SimpleTestCase):
    def test_the_client_never_gets_the_note_only_the_approver_sees(self):
        preview = {"member": {"name": "Sam"}, approvals.APPROVER_NOTE: "This account is an Admin."}

        self.assertEqual(approvals.for_client(preview), {"member": {"name": "Sam"}})
        self.assertEqual(approvals.approver_note(preview), "This account is an Admin.")
        self.assertEqual((approvals.for_client(["a"]), approvals.approver_note(["a"])), (["a"], ""))
        self.assertEqual(approvals.approver_note({"member": {}}), "")
