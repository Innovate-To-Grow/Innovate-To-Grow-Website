"""Compare ticket delivery through the live Admin form and MCP, without reaching a provider."""

from unittest.mock import patch

from django.db import transaction

from apps.event.models import EventRegistration
from apps.event.tests.helpers import make_event, make_member, make_registration, make_ticket
from apps.mcp_server.models import McpApproval
from apps.mcp_server.tests.helpers import decide

from ..workflows import EXECUTE, WorkflowTests, args
from .browser import outcome, submit


@patch("apps.event.services.ticket.mail.send_ticket_email")
class PairedTicketDelivery(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.opt_in()
        self.client.force_login(self.admin)
        self.event = make_event()
        self.ticket = make_ticket(self.event)
        self.member = make_member()
        self.values = {"member": str(self.member.pk), "event": str(self.event.pk), "ticket": str(self.ticket.pk)}

    def test_add_and_deliver(self, send):
        with transaction.atomic():
            with self.captureOnCommitCallbacks(execute=True):
                response = submit(self.client, EventRegistration, None, {**self.values, "send_ticket_email": True})
                self.assertEqual(response.status_code, 302)
                send.assert_not_called()
            send.assert_called_once()
            expected = outcome(send.call_args.args[0])
            transaction.set_rollback(True)
        send.reset_mock()
        with self.captureOnCommitCallbacks(execute=True):
            self.apply("tickets.create_and_send", values=self.values)
            send.assert_not_called()
        send.assert_called_once()
        self.assertEqual(outcome(send.call_args.args[0]), expected)
        self.assertEqual(outcome(EventRegistration.objects.get()), expected)

    def test_primary_email_changes_while_awaiting_approval(self, send):
        data = args("tickets.create_and_send", values=self.values)
        preview = self.ok(EXECUTE, data)
        self.assertNotIn("test@example.com", str(preview))
        self.assertIn("test@example.com", McpApproval.objects.get().preview["approver_note"])
        self.member.contact_emails.update(email_address="moved@example.org")
        with self.captureOnCommitCallbacks(execute=True):
            self.assertIn("reviewed data changed", self.finish(preview, EXECUTE, data, fail=True))
        send.assert_not_called()
        self.assertFalse(EventRegistration.objects.exists())

    def test_batch_callback_cannot_pick_up_a_different_address(self, send):
        reg = make_registration(self.member, self.event, self.ticket, attendee_secondary_email="secondary@example.org")
        params = {"pks": [str(reg.pk)]}
        preview = self.inspect("tickets.send", **params)
        self.assertEqual(preview["addresses_without_sign_in"], 1)
        self.assertEqual(preview["addresses_with_sign_in"], 1)
        with self.captureOnCommitCallbacks(execute=True):
            self.apply("tickets.send", **params)
            EventRegistration.objects.filter(pk=reg.pk).update(attendee_email="moved@example.org")
        send.assert_called_once()
        self.assertEqual(send.call_args.args[0].attendee_email, "test@example.com")

    def test_approved_replay_sends_once_and_legacy_proposal_can_still_be_applied(self, send):
        data = args("tickets.create_and_send", values=self.values)
        proposal = self.ok(EXECUTE, data)
        self.assertFalse(proposal["preview"].get("finish_in_admin"))
        decide(proposal, self.admin)
        send.assert_not_called()
        self.assertFalse(EventRegistration.objects.exists())
        with self.captureOnCommitCallbacks(execute=True):
            self.ok(EXECUTE, data)
        send.assert_called_once()

        second = make_member(email="legacy-ticket@example.invalid")
        legacy = self.ok(EXECUTE, args("tickets.create_and_send", values={**self.values, "member": str(second.pk)}))
        approval = McpApproval.objects.get(pk=legacy["approval_id"])
        approval.preview["finish_in_admin"] = True
        approval.save(update_fields=["preview"])
        with self.captureOnCommitCallbacks(execute=True):
            self.submit(legacy)
        self.assertEqual(send.call_count, 2)
