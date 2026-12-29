"""Approved contact workflows replay through MCP after the owner's typed review."""

from urllib.parse import urlsplit

from django.test import Client, override_settings

from apps.authn.models import ContactEmail
from apps.event.tests.helpers import make_member
from apps.mcp_server.models import McpApproval
from apps.mcp_server.tests.helpers import McpTestClient, make_connection, make_token

from ..workflows import EXECUTE, PREVIEW, WorkflowTests, args


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class ContactReplayTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.member = make_member()
        self.contact = ContactEmail.objects.create(
            member=self.member,
            email_address="alternate@example.com",
            email_type="secondary",
            verified=True,
        )

    def review(self, proposal, *, word, wrong_word):
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.admin)
        url = urlsplit(proposal["approval_url"]).path
        response = browser.get(url)
        self.assertContains(response, "Approve request")
        self.assertContains(response, 'name="confirmation_word"')
        form = {"decision": "approve", "csrfmiddlewaretoken": browser.cookies["csrftoken"].value}
        for confirmation_word in (wrong_word, word):
            self.assertEqual(browser.post(url, {**form, "confirmation_word": confirmation_word}).status_code, 302)
            expected = "approved" if confirmation_word == word else "pending"
            self.assertEqual(self.inspect("approval.status", approval_id=proposal["approval_id"])["status"], expected)

    def test_standalone_action_replays_and_records_receipt_on_its_grant(self):
        arguments = args("authn.ContactEmail.mark_unverified", pks=[str(self.contact.pk)])
        proposal = self.ok(EXECUTE, arguments)
        self.assertNotIn("finish_in_admin", proposal["preview"])
        self.review(proposal, word="approve", wrong_word="")
        self.contact.refresh_from_db()
        self.assertTrue(self.contact.verified)

        other = McpTestClient(make_token(make_connection(self.admin)))
        other_proposal, error = other.call_json(EXECUTE, arguments)
        self.assertFalse(error)
        self.assertNotEqual(other_proposal["approval_id"], proposal["approval_id"])
        self.assertEqual(self.ok(EXECUTE, arguments)["selected"], 1)
        self.contact.refresh_from_db()
        self.assertFalse(self.contact.verified)
        used = self.inspect("approval.status", approval_id=proposal["approval_id"])
        self.assertEqual((used["status"], used["execution"], used["receipt"]), ("used", "success", {"selected": 1}))
        message, error = other.call_json(PREVIEW, args("approval.status", approval_id=proposal["approval_id"]))
        self.assertTrue(error)
        self.assertIn("different connection", message)

    def test_primary_switch_keeps_its_confirmation_phrase(self):
        arguments = args("member.switch_primary", pk=str(self.member.pk), contact_id=str(self.contact.pk))
        proposal = self.ok(EXECUTE, arguments)
        self.review(proposal, word="switch", wrong_word="approve")
        self.assertNotEqual(self.member.get_primary_email(), self.contact.email_address)
        self.assertEqual(self.ok(EXECUTE, arguments)["primary_email"], self.contact.email_address)
        self.assertEqual(self.member.get_primary_email(), self.contact.email_address)

    def test_existing_browser_submission_preserves_its_original_path(self):
        arguments = args("authn.ContactEmail.mark_unverified", pks=[str(self.contact.pk)])
        proposal = self.ok(EXECUTE, arguments)
        row = McpApproval.objects.get(pk=proposal["approval_id"])
        row.preview["finish_in_admin"] = True
        row.save(update_fields=["preview"])

        self.assertIn("Do not repeat", self.ok(EXECUTE, arguments)["next_step"])
        self.assertEqual(self.submit(proposal), {"selected": 1})
        self.contact.refresh_from_db()
        self.assertFalse(self.contact.verified)
