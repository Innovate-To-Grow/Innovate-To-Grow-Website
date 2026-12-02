"""The one-tap sign-in link goes only to verified addresses; an unverified secondary gets the ticket without it."""

from email import message_from_bytes, policy

from botocore.exceptions import ClientError
from django.test import override_settings
from rest_framework.test import APIClient

from apps.event.models import EventRegistration
from apps.event.services.ticket.mail import send_ticket_email
from apps.event.tests.helpers import make_member, make_registration
from apps.event.tests.services.tickets.recipients.test_ticket_email_without_primary import _TicketRecipientsCase
from apps.mail.models import LoginLinkToken

LINK = "/login-link#token="
PAGE = "/event-registration?event=demo-day"


class UnverifiedSecondaryCopyTest(_TicketRecipientsCase):
    def setUp(self):
        super().setUp()
        self.rejected = set()
        self.member = make_member(email="jane@example.com", first_name="Jane", last_name="Doe")

    def _fake_send_raw_email(self, **kwargs):
        if self.rejected & set(kwargs["Destinations"]):
            self.sent.append(kwargs)
            raise ClientError({"Error": {"Code": "MessageRejected", "Message": "Rejected"}}, "SendRawEmail")
        return super()._fake_send_raw_email(**kwargs)

    def html(self, index) -> str:
        message = message_from_bytes(self.sent[index]["RawMessage"]["Data"], policy=policy.default)
        return message.get_body(preferencelist=("html",)).get_content()

    def destinations(self):
        return [call["Destinations"] for call in self.sent]

    def test_unverified_secondary_gets_the_ticket_without_the_sign_in_link(self):
        registration = make_registration(
            self.member, self.event, self.ticket, attendee_secondary_email="jane.typo@example.org"
        )

        send_ticket_email(registration)

        self.assertEqual(self.destinations(), [["jane@example.com"], ["jane.typo@example.org"]])
        self.assertIn(LINK, self.html(0))
        self.assertNotIn(LINK, self.html(1))
        self.assertIn(PAGE, self.html(1))
        self.assertIn(registration.ticket_code, self.html(1))
        registration.refresh_from_db()
        self.assertIsNotNone(registration.ticket_email_sent_at)
        self.assertEqual(registration.ticket_email_error, "")
        self.assertEqual(LoginLinkToken.objects.filter(registration=registration).count(), 1)

    def test_verified_secondary_shares_the_ticket_and_its_sign_in_link(self):
        registration = make_registration(
            self.member,
            self.event,
            self.ticket,
            attendee_secondary_email="jane.other@example.org",
            secondary_email_verified=True,
        )

        send_ticket_email(registration)

        self.assertEqual(self.destinations(), [["jane@example.com", "jane.other@example.org"]])
        self.assertIn(LINK, self.html(0))

    def test_phone_only_registrant_with_unverified_secondary_gets_no_sign_in_link(self):
        registration = self.phone_only_registration(attendee_secondary_email="pat.second@example.org")

        send_ticket_email(registration)

        self.assertEqual(self.destinations(), [["pat.second@example.org"]])
        self.assertNotIn(LINK, self.html(0))
        self.assertIn(PAGE, self.html(0))
        self.assertFalse(LoginLinkToken.objects.filter(registration=registration).exists())
        registration.refresh_from_db()
        self.assertIsNotNone(registration.ticket_email_sent_at)

    def test_a_failed_copy_leaves_the_delivered_ticket_recorded(self):
        registration = make_registration(
            self.member, self.event, self.ticket, attendee_secondary_email="jane.typo@example.org"
        )
        self.rejected = {"jane.typo@example.org"}

        with self.assertLogs("apps.event.services.ticket.unverified_copy", level="WARNING"):
            send_ticket_email(registration)

        self.assertEqual(self.destinations(), [["jane@example.com"], ["jane.typo@example.org"]])
        registration.refresh_from_db()
        self.assertIsNotNone(registration.ticket_email_sent_at)
        self.assertEqual(registration.ticket_email_error, "")
        self.assertEqual(LoginLinkToken.objects.filter(registration=registration).count(), 1)

    @override_settings(BACKGROUND_JOBS_ENABLED=True)
    def test_typed_secondary_on_the_registration_form_never_receives_the_link(self):
        client = APIClient()
        client.force_authenticate(self.member)
        created = client.post(
            "/event/registrations/",
            {
                "event_slug": "demo-day",
                "ticket_id": str(self.ticket.pk),
                "attendee_first_name": "Jane",
                "attendee_last_name": "Doe",
                "attendee_secondary_email": "jane.typo@example.org",
            },
            format="json",
        )
        self.assertEqual(created.status_code, 201)
        registration = EventRegistration.objects.get(member=self.member)
        self.assertFalse(registration.secondary_email_verified)

        resent = client.post(f"/event/my-tickets/{registration.pk}/resend-email/", {}, format="json")

        self.assertEqual(resent.status_code, 200)
        self.assertEqual(self.destinations(), [["jane@example.com"], ["jane.typo@example.org"]])
        self.assertIn(LINK, self.html(0))
        self.assertNotIn(LINK, self.html(1))
