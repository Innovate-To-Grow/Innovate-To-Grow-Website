"""An event audience is personalized with the attendee's name, not the account's, when the send is queued for the
worker or resumed (finding s08-04): the recipient log stores the audience row's names; an old log without them
falls back to its member's account name."""

from django.core.cache import cache
from django.test import TestCase

from apps.authn.models import ContactPhone
from apps.event.tests.helpers import make_event, make_member, make_registration, make_superuser, make_ticket
from apps.mail.models import EmailCampaign, RecipientLog, SmsCampaign, SmsRecipientLog
from apps.mail.services.campaign.dispatch import queue_email_campaign, queue_sms_campaign, resume, sms_job
from apps.mail.services.campaign.dispatch.email_job import _render_recipient_email
from apps.mail.services.campaign.send.recipient_names import log_names, new_email_log

TEMPLATE = "Dear {{first_name}} {{last_name}} ({{full_name}})"


class LogNamesTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.sender = make_superuser()
        self.event = make_event()
        # The account was renamed after registering; the registration keeps the attendee's name.
        self.member = make_member("attendee@example.com", first_name="Bob", last_name="Jones")
        make_registration(
            self.member,
            self.event,
            make_ticket(self.event),
            attendee_first_name="Robert",
            attendee_last_name="Smith",
            attendee_email="attendee@example.com",
        )


class EmailLogNamesTests(LogNamesTestCase):
    def _queued_log(self):
        campaign = EmailCampaign.objects.create(
            name="Event mail", subject=TEMPLATE, body="<p>Hi</p>", audience_type="event_registrants", event=self.event
        )
        queue_email_campaign(campaign, sent_by=self.sender)
        return RecipientLog.objects.select_related("campaign", "member").get(campaign=campaign)

    def test_a_queued_email_is_personalized_with_the_attendee_name(self):
        log = self._queued_log()

        self.assertEqual((log.first_name, log.last_name), ("Robert", "Smith"))
        subject, *_rest = _render_recipient_email(log)
        self.assertEqual(subject, "Dear Robert Smith (Robert Smith)")

    def test_an_old_log_without_names_falls_back_to_the_member(self):
        log = self._queued_log()
        RecipientLog.objects.filter(pk=log.pk).update(first_name="", last_name="")
        log = RecipientLog.objects.select_related("campaign", "member").get(pk=log.pk)

        subject, *_rest = _render_recipient_email(log)

        self.assertEqual(subject, "Dear Bob Jones (Robert Smith)")

    def test_a_resumed_recipient_keeps_the_attendee_name(self):
        log = self._queued_log()

        row = resume._recipient(log, "email", log.email_address)

        self.assertEqual((row["first_name"], row["last_name"]), ("Robert", "Smith"))

    def test_the_in_process_send_stores_the_audience_names(self):
        campaign = EmailCampaign.objects.create(name="Direct", subject="Hi", body="<p>Hi</p>")
        recipient = {
            "member_id": self.member.pk,
            "email": "attendee@example.com",
            "first_name": "Robert",
            "last_name": "S" * 200,
            "full_name": "Robert S",
        }

        log = new_email_log(campaign, recipient)
        log.save()

        log.refresh_from_db()
        self.assertEqual((log.first_name, log.last_name), ("Robert", "S" * 150))
        self.assertEqual(log.attempts, 1)

    def test_a_recipient_without_names_stores_blanks(self):
        self.assertEqual(log_names({"first_name": None}), {"first_name": "", "last_name": ""})


class SmsLogNamesTests(LogNamesTestCase):
    def setUp(self):
        super().setUp()
        ContactPhone.objects.create(member=self.member, phone_number="2095550188", verified=True, subscribe=True)

    def _queued_log(self):
        campaign = SmsCampaign.objects.create(
            name="Event text", message=TEMPLATE, audience_type="event_registrants", event=self.event
        )
        queue_sms_campaign(campaign, sent_by=self.sender)
        return SmsRecipientLog.objects.select_related("campaign", "member").get(campaign=campaign)

    def test_a_queued_text_is_personalized_with_the_attendee_name(self):
        log = self._queued_log()

        self.assertEqual((log.first_name, log.last_name), ("Robert", "Smith"))
        row = sms_job._recipient(log)
        self.assertEqual((row["first_name"], row["last_name"], row["full_name"]), ("Robert", "Smith", "Robert Smith"))

    def test_an_old_text_log_without_names_falls_back_to_the_member(self):
        log = self._queued_log()
        SmsRecipientLog.objects.filter(pk=log.pk).update(first_name="", last_name="")
        log = SmsRecipientLog.objects.select_related("campaign", "member").get(pk=log.pk)

        row = sms_job._recipient(log)

        self.assertEqual((row["first_name"], row["last_name"]), ("Bob", "Jones"))
