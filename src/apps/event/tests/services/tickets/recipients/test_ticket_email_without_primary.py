"""A phone-only registrant has no primary email: the ticket goes to the secondary address alone, or nowhere."""

from unittest.mock import patch

from botocore.exceptions import ClientError
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.authn.models import ContactPhone, Member
from apps.core.models import AWSCredentialConfig, BackgroundJob, EmailServiceConfig
from apps.core.tests.services.delivery_rates.helpers import FakeClock
from apps.event.services.ticket.jobs import send_ticket_email_job
from apps.event.services.ticket.mail import TicketEmailNoRecipient, send_ticket_email
from apps.event.tests.helpers import make_event, make_registration, make_ticket
from apps.event.views.registration.create.notifications import send_initial_ticket_email
from apps.mail.models import LoginLinkToken


class _TicketRecipientsCase(TestCase):
    """SES behind the real email facade; an empty destination is rejected the way SES rejects it."""

    def setUp(self):
        cache.clear()
        FakeClock(timezone.now()).install(self)
        AWSCredentialConfig.objects.create(
            name="AWS", is_active=True, access_key_id="AKID", secret_access_key="SECRET", default_region="us-west-2"
        )
        EmailServiceConfig.objects.create(name="Mail", is_active=True, provider="ses", from_email="i2g@example.edu")
        self.sent = []
        patcher = patch("apps.core.services.email.ses.boto3.client")
        patcher.start().return_value.send_raw_email.side_effect = self._fake_send_raw_email
        self.addCleanup(patcher.stop)
        self.event = make_event(registration_open=True, allow_secondary_email=True, slug="demo-day")
        self.ticket = make_ticket(self.event)

    def _fake_send_raw_email(self, **kwargs):
        self.sent.append(kwargs)
        if any(not address for address in kwargs["Destinations"]):
            raise ClientError(
                {
                    "Error": {"Code": "InvalidParameterValue", "Message": "Missing final '@domain'"},
                    "ResponseMetadata": {"HTTPStatusCode": 400},
                },
                "SendRawEmail",
            )
        return {"MessageId": f"ses-{len(self.sent)}"}

    def raw_message(self, index=-1) -> str:
        return self.sent[index]["RawMessage"]["Data"].decode("utf-8", "replace")

    def phone_only_registration(self, **kwargs):
        member = Member.objects.create_user(password="x-Password-123", first_name="Pat", last_name="Phone")
        ContactPhone.objects.create(member=member, phone_number="2095550100", region="1-US", verified=True)
        return make_registration(member, self.event, self.ticket, **kwargs)


class TicketEmailWithoutPrimaryTest(_TicketRecipientsCase):
    def test_secondary_address_alone_gets_the_ticket(self):
        registration = self.phone_only_registration(attendee_secondary_email="pat.second@example.org")
        self.assertEqual(registration.attendee_email, "")

        send_ticket_email(registration)

        self.assertEqual([call["Destinations"] for call in self.sent], [["pat.second@example.org"]])
        registration.refresh_from_db()
        self.assertIsNotNone(registration.ticket_email_sent_at)
        self.assertEqual(registration.ticket_email_error, "")

    def test_no_address_sends_nothing_and_records_no_error(self):
        registration = self.phone_only_registration(ticket_email_error="Ticket email delivery provider failed.")

        with self.assertRaises(TicketEmailNoRecipient):
            send_ticket_email(registration)

        self.assertEqual(self.sent, [])
        self.assertFalse(LoginLinkToken.objects.filter(registration=registration).exists())
        registration.refresh_from_db()
        self.assertIsNone(registration.ticket_email_sent_at)
        self.assertEqual(registration.ticket_email_error, "")

    @override_settings(BACKGROUND_JOBS_ENABLED=True)
    def test_queued_ticket_job_without_an_address_completes_quietly(self):
        registration = self.phone_only_registration()
        send_initial_ticket_email(registration)
        job = BackgroundJob.objects.get(kind="event.ticket_email")

        send_ticket_email_job(job)  # Nothing to email: the job ends without an error to retry or record.

        self.assertEqual(self.sent, [])
        self.assertFalse(LoginLinkToken.objects.filter(registration=registration).exists())
        registration.refresh_from_db()
        self.assertEqual(registration.ticket_email_error, "")
