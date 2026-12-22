"""Overlapping ticket sends (the initial job and the member's resend) never revoke a newer send's sign-in link."""

from unittest.mock import patch

from django.core.cache import cache
from django.utils import timezone

from apps.core.services.email import DeliveryResult
from apps.event.models import EventRegistration
from apps.event.services.ticket.mail import send_ticket_email
from apps.event.services.ticket.message import _issue_ticket_login_link, _prepare_ticket_login_link
from apps.event.tests.services.tickets.mail.test_ticket_mail import _mock_config, _SendTicketEmailCase
from apps.mail.models import LoginLinkToken


@patch("apps.event.services.ticket.mail._load_config", return_value=_mock_config(ses_configured=True))
@patch("apps.event.services.ticket.mail.deliver_email")
class OverlappingTicketSendsTest(_SendTicketEmailCase):
    def setUp(self):
        super().setUp()
        cache.clear()

    def active_links(self):
        return set(self.registration.login_tokens.filter(expires_at__gt=timezone.now()).values_list("pk", flat=True))

    def test_a_send_accepted_while_a_newer_send_is_in_flight_keeps_the_newer_link(self, deliver, _config):
        _issue_ticket_login_link(self.registration)
        earlier_email_link = LoginLinkToken.objects.get(registration=self.registration)
        in_flight = []

        def accept_while_a_resend_issues_its_link(message, **kwargs):
            # The member's resend starts while this send waits for the provider: its link already exists.
            in_flight.append(_prepare_ticket_login_link(EventRegistration.objects.get(pk=self.registration.pk))[1])
            return DeliveryResult(provider="ses", message_id="ticket-1")

        deliver.side_effect = accept_while_a_resend_issues_its_link
        send_ticket_email(self.registration)

        active = self.active_links()
        self.assertIn(in_flight[0].pk, active)  # The resend's email will still carry a working link.
        self.assertNotIn(earlier_email_link.pk, active)  # An earlier email's link is revoked as before.
        self.assertEqual(len(active), 2)

    def test_overlapping_sends_leave_the_newest_link_valid(self, deliver, _config):
        messages = []

        def deliver_while_a_resend_completes(message, **kwargs):
            messages.append(message)
            if len(messages) == 1:
                # The resend runs to completion while the initial ticket waits for the provider.
                send_ticket_email(EventRegistration.objects.get(pk=self.registration.pk))
            return DeliveryResult(provider="ses", message_id=f"ticket-{len(messages)}")

        deliver.side_effect = deliver_while_a_resend_completes
        send_ticket_email(self.registration)

        self.assertEqual(len(messages), 2)
        older, newer = self.registration.login_tokens.order_by("pk")
        # Previously each acceptance revoked the other's link and both delivered emails carried dead links.
        self.assertEqual(self.active_links(), {newer.pk})
        self.assertIn(newer.token, messages[1].html_body)
