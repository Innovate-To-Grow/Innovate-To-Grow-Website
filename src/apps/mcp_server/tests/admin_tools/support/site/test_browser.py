"""MCP may prepare a protected proposal. Only the grant owner's CSRF-checked Admin POST can apply it."""

from datetime import timedelta
from unittest.mock import patch
from urllib.parse import urlsplit

from django.contrib.admin.models import CHANGE, LogEntry
from django.test import Client, override_settings
from django.utils import timezone

from apps.authn.models import Member
from apps.core.models import SendVerificationConfig
from apps.event.tests.helpers import make_member
from apps.mcp_server.models import McpApproval, McpCallLog
from apps.mcp_server.services.operations.framework.registry import OPERATIONS
from apps.mcp_server.services.operations.framework.replay import REPLAYABLE_SHEET_WRITES, SEND_VERIFICATION_WRITES
from apps.mcp_server.services.tools.admin.bridge.exposure import READ_ONLY_CONFIG_LABELS
from apps.mcp_server.tests.admin.approvals_base import decide_url
from apps.mcp_server.tests.helpers import McpTestClient, decide, make_admin, make_connection, make_token

from ..workflows import DESCRIBE, EXECUTE, PREVIEW, WorkflowTests, args


class MemberAccessReviewTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.member = make_member()

    def test_inactive_member_cannot_be_proposed_for_admin_access(self):
        Member.objects.filter(pk=self.member.pk).update(is_active=False)
        call = args("member.access", pk=str(self.member.pk), admin=True)
        for tool in (PREVIEW, EXECUTE):
            self.assertIn("Activate", self.fails(tool, call))
        self.assertFalse(McpApproval.objects.exists())

    def test_inactive_legacy_staff_review_describes_effective_role(self):
        Member.objects.filter(pk=self.member.pk).update(is_active=False, is_staff=True)
        self.ok(EXECUTE, args("member.access", pk=str(self.member.pk), admin=False))
        self.assertIn("without Admin access", McpApproval.objects.get().preview["approver_note"])


class OwnerSubmissionTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.target = make_member()
        self.action = args("member.access", pk=str(self.target.pk), admin=True)
        self.proposal = self.old_proposal(self.action)
        self.url = urlsplit(self.proposal["approval_url"]).path
        self.pk = self.proposal["approval_id"]
        self.row = McpApproval.objects.get(pk=self.pk)

    def old_proposal(self, arguments):
        proposal = self.ok(EXECUTE, arguments)
        row = McpApproval.objects.get(pk=proposal["approval_id"])
        row.preview["finish_in_admin"] = True
        row.save(update_fields=["preview"])
        return proposal

    def unchanged(self):
        self.assertFalse(Member.objects.get(pk=self.target.pk).is_staff)
        self.assertFalse(McpCallLog.objects.filter(tool=EXECUTE, status="success").exists())

    def test_protected_writes_match_their_owner_submission_policy(self):
        for operation in OPERATIONS.values():
            if operation.model.lower() in READ_ONLY_CONFIG_LABELS and operation.permission != "view":
                with self.subTest(name=operation.name):
                    owner_submission = operation.name not in REPLAYABLE_SHEET_WRITES | SEND_VERIFICATION_WRITES | {
                        "mail.SmsConfig.change"
                    }
                    self.assertIs(operation.finish_in_admin, owner_submission)
                    self.assertIs(self.ok(DESCRIBE, {"operation": operation.name})["finish_in_admin"], owner_submission)
        self.assertIn("Do not repeat", self.ok(EXECUTE, self.action)["next_step"])
        self.assertEqual(self.inspect("approval.status", approval_id=self.pk)["status"], "pending")
        self.assertEqual(self.ok(EXECUTE, self.action)["approval_id"], self.pk)
        self.assertIn(
            "Invalid operation",
            self.fails(EXECUTE, args("member.access", pk=str(self.target.pk), admin=True, apply=True)),
        )
        self.unchanged()

    def test_an_ordinary_rpc_cannot_use_even_an_approved_proposal(self):
        decide(self.proposal, self.admin)
        self.assertIn("signed-in owner", self.fails(EXECUTE, self.action))
        self.unchanged()

    def test_owner_only_csrf_challenge_and_replay(self):
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(make_admin("other@example.org"))
        self.assertEqual(browser.get(self.url).status_code, 404)
        browser.force_login(self.admin)
        self.assertContains(browser.get(self.url), "Apply in I2G Admin")
        data = {"decision": "apply", "confirmation_word": "approve"}
        self.assertEqual(browser.post(self.url, data).status_code, 403)
        data["csrfmiddlewaretoken"] = browser.cookies["csrftoken"].value
        for bad in (dict(data, decision="approve"), dict(data, confirmation_word="")):
            self.assertEqual(browser.post(self.url, bad).status_code, 302)
            self.unchanged()
        for _ in range(2):
            self.assertEqual(browser.post(self.url, data).status_code, 302)
        self.assertTrue(Member.objects.get(pk=self.target.pk).is_staff)
        done = self.inspect("approval.status", approval_id=self.pk)
        self.assertEqual((done["status"], done["execution"]), ("used", "success"))
        self.assertEqual(done["receipt"], {"pk": str(self.target.pk), "admin_role": "admin"})
        self.assertEqual(self.ok("get_member", {"member_id": str(self.target.pk)})["admin_role"], "admin")
        other = McpTestClient(make_token(make_connection(self.admin)))
        value, error = other.call_json(PREVIEW, args("approval.status", approval_id=self.pk))
        self.assertTrue(error)
        self.assertIn("different connection", value)
        only = McpCallLog.objects.get(tool=EXECUTE, status="success")
        self.assertEqual(only.actor, self.admin)
        self.assertEqual(only.client_name, "I2G Admin (owner submission)")

    def test_demotion_receipt_confirms_the_single_member(self):
        self.submit(self.proposal)
        target_id = str(self.target.pk)
        removal = self.old_proposal(args("member.access", pk=target_id, admin=False))
        self.assertEqual(self.submit(removal), {"pk": target_id, "admin_role": "member"})
        self.assertFalse(Member.objects.get(pk=target_id).is_staff)

    def test_revocation_substituted_input_and_expiry_never_apply(self):
        self.client.force_login(self.admin)
        for change in (
            {"arguments": args("member.access", pk=str(self.target.pk), admin=False)},
            {"expires_at": timezone.now() - timedelta(seconds=1)},
        ):
            McpApproval.objects.filter(pk=self.pk).update(**change)
            self.client.post(self.url, {"decision": "apply", "confirmation_word": "approve"})
            self.unchanged()
            self.row.save()
        self.connection.revoked_at = timezone.now()
        self.connection.save()
        self.client.post(self.url, {"decision": "apply", "confirmation_word": "approve"})
        self.unchanged()

    def test_contact_descriptions_show_only_permitted_controls(self):
        for call in (
            {"operation": "member.add_with_contacts"},
            {"operation": "member.contacts", "pk": str(self.target.pk)},
        ):
            data = self.ok(DESCRIBE, call)
            self.assertFalse(data["finish_in_admin"])
            keys = {field["name"] for field in data["fields"]}
            self.assertFalse(keys & {"password", "password1", "password2", "is_staff", "is_superuser"})
            inlines = {item["model"]: item for item in data["inlines"]}
            self.assertIn("email_address", inlines["authn.ContactEmail"]["create_fields"])
            self.assertIn("phone_number", inlines["authn.ContactPhone"]["create_fields"])

    def test_unconsumed_decision_rolls_back_and_logs_a_failed_attempt(self):
        with patch("apps.mcp_server.services.operations.framework.browser.run_tool", return_value={}):
            self.assertIn("could not be applied", self.submit(self.proposal, fail=True))
        self.unchanged()
        entry = LogEntry.objects.get(object_id=self.pk, change_message__contains="owner submission failed")
        self.assertEqual(entry.user, self.admin)

    def test_status_is_bound_to_the_requesting_connection(self):
        self.row.connection = make_connection(self.admin)
        self.row.save()
        self.assertIn("different connection", self.fails(PREVIEW, args("approval.status", approval_id=self.pk)))
        self.unchanged()


class SendVerificationConfigTests(WorkflowTests):
    @override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
    def test_live_change_requires_typed_approval_and_records_the_actor(self):
        config = SendVerificationConfig.objects.create(name="Live", is_active=True)
        call = args("core.SendVerificationConfig.change", pk=str(config.pk), values={"mode": "pause", "key_version": 2})
        preview = self.ok(EXECUTE, call)
        self.assertFalse(preview["preview"].get("finish_in_admin"))
        approval = McpApproval.objects.get(pk=preview["approval_id"])
        self.client.force_login(self.admin)
        for phrase in ("", "incorrect", "approve"):
            self.client.post(decide_url(approval), {"decision": "approve", "confirmation_word": phrase})
            approval.refresh_from_db()
            self.assertEqual(approval.status, "approved" if phrase == "approve" else "pending")
            config.refresh_from_db()
            self.assertEqual((config.mode, config.key_version), ("observe", 1))
        self.ok(EXECUTE, call)
        config.refresh_from_db()
        approval.refresh_from_db()
        self.assertEqual((config.mode, config.key_version), ("pause", 2))
        self.assertEqual((approval.status, approval.execution_call.actor), ("used", self.admin))
        self.assertTrue(LogEntry.objects.filter(user=self.admin, object_id=str(config.pk), action_flag=CHANGE).exists())
