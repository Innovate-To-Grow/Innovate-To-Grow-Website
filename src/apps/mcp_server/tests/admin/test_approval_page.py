"""The "Approve or deny" page: the only place a destructive MCP call is approved. Approving takes the typed word when
I2G Admin asks for typed confirmations; every decision lands in the admin history; a closed request stays closed."""

import uuid
from datetime import timedelta

from django.contrib import admin
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.messages import get_messages
from django.core.exceptions import PermissionDenied
from django.test import RequestFactory, override_settings
from django.utils import timezone

from apps.authn.models import Member
from apps.mcp_server.admin.approval_view import TOO_LATE, TYPE_TO_APPROVE, decision_page
from apps.mcp_server.models import McpApproval
from apps.mcp_server.services.tools.core.approvals import APPROVER_NOTE

from .approvals_base import REASON, ApprovalAdminTestCase, change_url, decide_url

Status = McpApproval.Status


@override_settings(ADMIN_REQUIRE_CONFIRMATION=True)  # as in production (the test settings turn it off)
class DecisionPageTests(ApprovalAdminTestCase):
    def post(self, **data):
        return self.client.post(decide_url(self.approval), data)

    def messages(self, response) -> list[str]:
        return [str(message) for message in get_messages(response.wsgi_request)]

    def assert_status(self, status):
        self.approval.refresh_from_db()
        self.assertEqual(self.approval.status, status)

    def test_the_page_shows_what_is_asked_and_who_asks(self):
        response = self.client.get(decide_url(self.approval))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "admin/mcp_server/approval.html")
        for text in (REASON, "Semester: 2025-2 Fall", "Test connection", "projects.Semester", 'value="approve"'):
            self.assertContains(response, text)
        self.assertContains(response, 'name="confirmation_word"')
        self.assertNotContains(response, 'id="approval-approver-note"')

    def test_a_note_for_the_approver_shows_above_the_preview_and_only_here(self):
        note = "This account is an Admin: deactivating it also removes its Admin access."
        McpApproval.objects.filter(pk=self.approval.pk).update(preview={"would_delete": ["x"], APPROVER_NOTE: note})

        response = self.client.get(decide_url(self.approval))

        self.assertContains(response, 'id="approval-approver-note"')
        self.assertContains(response, note, count=1)  # not repeated in the preview's JSON
        self.assertContains(response, "the AI client is not told this")
        self.assertNotContains(response, APPROVER_NOTE)

    def test_approving_needs_the_typed_word(self):
        response = self.post(decision="approve", confirmation_word="yes")

        self.assertRedirects(response, decide_url(self.approval), fetch_redirect_response=False)
        # The word is checked in any letter case, so the message does not say "exactly" (R2-F-15b).
        self.assertIn(TYPE_TO_APPROVE, self.messages(response))
        self.assertNotIn("exactly", TYPE_TO_APPROVE)
        self.assert_status(Status.PENDING)

        response = self.post(decision="approve", confirmation_word=" Approve ")

        self.assertRedirects(response, change_url(self.approval), fetch_redirect_response=False)
        self.assert_status(Status.APPROVED)
        self.assertEqual(self.approval.decided_by, self.approver)
        self.assertGreater(self.approval.expires_at, timezone.now() + timedelta(minutes=9))
        entry = LogEntry.objects.get(object_id=str(self.approval.pk))
        self.assertEqual((entry.action_flag, entry.user), (CHANGE, self.approver))
        self.assertEqual(entry.change_message, "Approved the MCP call delete_record.")

    def test_denying_needs_no_word(self):
        response = self.post(decision="deny")

        self.assert_status(Status.DENIED)
        self.assertIn("Denied.", self.messages(response)[0])
        self.assertEqual(LogEntry.objects.get().change_message, "Denied the MCP call delete_record.")

    @override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
    def test_without_typed_confirmations_one_click_approves(self):
        self.assertNotContains(self.client.get(decide_url(self.approval)), 'name="confirmation_word"')

        self.post(decision="approve")

        self.assert_status(Status.APPROVED)

    def test_a_closed_request_is_not_decided_again(self):
        McpApproval.objects.filter(pk=self.approval.pk).update(status=Status.DENIED)
        self.assertContains(self.client.get(decide_url(self.approval)), 'id="approval-closed"')

        response = self.post(decision="approve", confirmation_word="approve")

        self.assertIn(TOO_LATE, self.messages(response))
        self.assert_status(Status.DENIED)
        self.assertFalse(LogEntry.objects.exists())

    def test_a_lapsed_request_cannot_be_approved(self):
        McpApproval.objects.filter(pk=self.approval.pk).update(expires_at=timezone.now() - timedelta(seconds=1))

        response = self.post(decision="approve", confirmation_word="approve")

        self.assertIn(TOO_LATE, self.messages(response))
        self.assert_status(Status.PENDING)
        self.assertEqual(McpApproval.objects.get(pk=self.approval.pk).state_label(), "Lapsed")

    def test_an_unknown_decision_changes_nothing(self):
        response = self.post(decision="maybe")

        self.assertIn("Choose Approve or Deny.", self.messages(response))
        self.assert_status(Status.PENDING)

    def test_other_methods_and_unknown_requests(self):
        self.assertEqual(self.client.put(decide_url(self.approval)).status_code, 405)
        self.assertEqual(self.client.get(decide_url(McpApproval(pk=uuid.uuid4()))).status_code, 404)

    def test_only_admins_get_the_page(self):
        member = Member.objects.create_user(email="member@example.com", password="pw-Member-123!", is_active=True)
        self.client.force_login(member)

        response = self.post(decision="approve", confirmation_word="approve")

        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])
        self.assert_status(Status.PENDING)
        # The page checks for itself too, whatever view wraps it.
        request = RequestFactory().post(decide_url(self.approval), {"decision": "approve"})
        request.user = member
        with self.assertRaises(PermissionDenied):
            decision_page(admin.site._registry[McpApproval], request, self.approval.pk)
        self.assert_status(Status.PENDING)
