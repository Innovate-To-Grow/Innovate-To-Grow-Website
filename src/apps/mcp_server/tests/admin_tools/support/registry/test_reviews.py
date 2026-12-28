from datetime import timedelta
from unittest.mock import patch

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.cms.models import Menu
from apps.mcp_server.models import McpApproval, McpCallLog
from apps.mcp_server.services.tools.core import approvals
from apps.mcp_server.tests.helpers import decide, make_admin
from apps.projects.models import Semester

from .. import make_semester
from ..workflows import EXECUTE, WorkflowTests, args


class BrowserDecisionTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def pending(self, operation, **info):
        return McpApproval.objects.create(
            connection=self.connection,
            tool=EXECUTE,
            expires_at=timezone.now() + timedelta(minutes=10),
            preview={"operation": operation, **info},
        )

    @override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
    def test_specific_confirmation_words_are_checked_on_authenticated_post(self):
        for op, preview, word in (
            ("forms.delete_responses", {}, "DELETE"),
            ("tickets.send", {"event": "Fall Showcase"}, "Fall Showcase"),
            ("jobs.retry", {"duplicate_risk": True}, "retry with duplicate risk"),
            ("helpdesk.Ticket.merge_tickets", {}, "MERGE"),
            ("helpdesk.Ticket.mark_spam", {}, "SPAM"),
            ("projects.publish_all", {}, "publish all"),
            ("projects.import", {}, "import"),
            ("members.apply", {}, "import"),
            ("member.switch_primary", {}, "switch"),
        ):
            with self.subTest(op=op):
                approval = self.pending(op, **preview)
                url = reverse(approvals.DECISION_URL, args=[approval.pk])
                self.assertContains(self.client.get(url), word)
                wrong = word.lower() if op in {"tickets.send", "forms.delete_responses"} else "approve"
                self.client.post(url, {"decision": "approve", "confirmation_word": wrong})
                approval.refresh_from_db()
                self.assertTrue(approval.is_open)
                self.client.post(url, {"decision": "approve", "confirmation_word": word})
                approval.refresh_from_db()
                self.assertEqual(approval.status, approval.Status.APPROVED)
                self.assertEqual(approval.decided_by, self.admin)

    @override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
    def test_attestations_required_even_with_general_typing_disabled(self):
        for op, preview, checkbox in (
            (
                "monitor.address_action",
                {"typed": "a@example.org", "attest_address": "b@example.org"},
                "address_acknowledged",
            ),
            ("inbox.reply", {"includes_original": True}, "quote_acknowledged"),
        ):
            approval = self.pending(op, **preview)
            url = reverse(approvals.DECISION_URL, args=[approval.pk])
            self.assertContains(self.client.get(url), checkbox)
            decision = {"decision": "approve", "confirmation_word": preview.get("typed", "")}
            self.client.post(url, decision)
            approval.refresh_from_db()
            self.assertTrue(approval.is_open)
            self.client.post(url, {**decision, checkbox: "on"})
            approval.refresh_from_db()
            self.assertEqual(approval.status, approval.Status.APPROVED)

    @override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
    def test_ticket_resend_all_requires_the_event_name(self):
        approval = self.pending("tickets.send", event="Fall Showcase")
        url = reverse(approvals.DECISION_URL, args=[approval.pk])
        self.client.post(url, {"decision": "approve", "confirmation_word": "fall showcase"})
        approval.refresh_from_db()
        self.assertTrue(approval.is_open)
        self.client.post(url, {"decision": "approve", "confirmation_word": "Fall Showcase"})
        approval.refresh_from_db()
        self.assertEqual(approval.status, approval.Status.APPROVED)

    def test_stale_approval_cannot_authorize_new_state_or_be_replayed(self):
        semester = make_semester()
        data = args("projects.publish_all")
        decision = self.ok(EXECUTE, data)
        decide(decision, self.admin)
        Semester.objects.filter(pk=semester.pk).update(year=2031)
        self.assertIn("reviewed data changed", self.fails(EXECUTE, data))
        second = self.ok(EXECUTE, data)
        self.assertEqual(second["status"], "approval_required")
        self.assertNotEqual(second["approval_id"], decision["approval_id"])
        self.assertFalse(Semester.objects.get().is_published)
        decide(second, self.admin)
        self.ok(EXECUTE, data)
        self.assertTrue(Semester.objects.get().is_published)

    def test_long_inputs_are_reviewable_and_shortened_in_call_log(self):
        values = {"name": "large", "items": [{"title": "Home", "url": "/", "description": "x" * 22000 + "tail"}]}
        review = self.ok("create_record", {"model": "cms.Menu", "values": values})
        approval = McpApproval.objects.get(pk=review["approval_id"])
        self.assertIn("_truncated", McpCallLog.objects.get().arguments)
        self.assertIn("tail", str(approval.arguments))
        self.assertFalse(Menu.objects.exists())

    def test_named_operation_requests_and_logs_are_private_to_connection_owner(self):
        self.ok("preview_admin_operation", args("projects.publish_all"))
        payload = self.ok(EXECUTE, args("projects.publish_all"))
        approval = McpApproval.objects.get(pk=payload["approval_id"])
        decision = reverse(approvals.DECISION_URL, args=[approval.pk])
        other = make_admin("other-admin@example.org")
        self.assertFalse(approvals.decide(approval, by=other, approve=True))
        self.client.force_login(other)
        self.assertEqual(self.client.get(decision).status_code, 404)
        self.assertEqual(self.client.post(decision, {"decision": "approve"}).status_code, 404)
        for name in ("mcpcalllog", "mcpapproval"):
            listing = self.client.get(reverse(f"admin:mcp_server_{name}_changelist"))
            self.assertEqual(listing.context["cl"].result_count, 0)
        for pk in McpCallLog.objects.values_list("pk", flat=True):
            url = reverse("admin:mcp_server_mcpcalllog_roll_back_call", args=[pk])
            self.assertEqual(self.client.get(url).status_code, 404)
        approval.refresh_from_db()
        self.assertTrue(approval.is_open)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(decision), "projects.publish_all")
        self.client.post(decision, {"decision": "approve", "confirmation_word": "publish all"})
        self.assertEqual(self.ok(EXECUTE, args("projects.publish_all"))["operation"], "projects.publish_all")

    def test_reviewer_demoted_in_db_and_concurrent_decisions_are_rejected(self):
        approval = self.pending("other")
        admin = make_admin()
        type(admin).objects.filter(pk=admin.pk).update(is_staff=False, is_superuser=False)
        self.assertFalse(approvals.decide(approval, by=admin, approve=True))
        approval.status = approval.Status.APPROVED

        class Context:
            connection = self.connection
            revision = ""

        with (
            patch.object(approvals, "find", return_value=approval),
            self.assertRaisesMessage(approvals.ToolError, "already approved"),
        ):
            approvals.request(Context(), EXECUTE, {}, reasons=[], preview={})
