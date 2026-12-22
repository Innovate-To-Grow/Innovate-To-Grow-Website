"""An SES event reaches a recipient whose send response never came back only through exact, well-formed tags.

The pre-send correlation (``i2g_recipient_id`` + ``i2g_delivery_attempt`` + the destination) is the one way an event
can claim a log that has no provider message id yet. Anything malformed, ambiguous or out of range must leave the log
untouched rather than marking a recipient delivered on someone else's event.
"""

import json

from django.core.cache import cache
from django.test import TestCase

from apps.event.tests.helpers import make_member
from apps.mail.models import EmailCampaign, RecipientLog
from apps.mail.services.email_monitoring.ses_events import process_sns_envelope

ADDRESS = "inflight@example.com"


class DeliveryCorrelationTagTests(TestCase):
    def setUp(self):
        cache.clear()
        campaign = EmailCampaign.objects.create(
            subject="In flight", body="<p>Hi</p>", audience_type="manual", manual_emails=ADDRESS, status="sending"
        )
        self.log = RecipientLog.objects.create(
            campaign=campaign,
            member=make_member(email=ADDRESS),
            email_address=ADDRESS,
            status="processing",
            attempts=1,
        )

    def deliver(self, mail_overrides, *, sns_id="sns-1"):
        mail = {
            "messageId": "ses-inflight",
            "destination": [ADDRESS],
            "tags": {"i2g_recipient_id": [str(self.log.pk)], "i2g_delivery_attempt": ["1"]},
            **mail_overrides,
        }
        process_sns_envelope(
            {
                "Type": "Notification",
                "MessageId": sns_id,
                "Message": json.dumps({"eventType": "Delivery", "mail": mail}),
            }
        )
        self.log.refresh_from_db()

    def assert_untouched(self):
        self.assertEqual((self.log.status, self.log.provider_message_id), ("processing", ""))
        self.assertIsNone(self.log.delivered_at)

    def test_exact_tags_adopt_the_message_id_and_record_the_delivery(self):
        self.deliver({})
        self.assertEqual(
            (self.log.status, self.log.provider, self.log.provider_message_id), ("delivered", "ses", "ses-inflight")
        )
        self.assertIsNotNone(self.log.delivered_at)

    def test_malformed_tags_never_match(self):
        rid = str(self.log.pk)
        cases = {
            "tags not an object": {"tags": [rid]},
            "destination not a list": {"destination": ADDRESS},
            "two recipient ids": {"tags": {"i2g_recipient_id": [rid, rid], "i2g_delivery_attempt": ["1"]}},
            "recipient id not a list": {"tags": {"i2g_recipient_id": rid, "i2g_delivery_attempt": ["1"]}},
            "two attempts": {"tags": {"i2g_recipient_id": [rid], "i2g_delivery_attempt": ["1", "1"]}},
            "attempt not a number": {"tags": {"i2g_recipient_id": [rid], "i2g_delivery_attempt": ["one"]}},
            "recipient id not a uuid": {"tags": {"i2g_recipient_id": ["42"], "i2g_delivery_attempt": ["1"]}},
            "attempt zero": {"tags": {"i2g_recipient_id": [rid], "i2g_delivery_attempt": ["0"]}},
            "attempt out of range": {"tags": {"i2g_recipient_id": [rid], "i2g_delivery_attempt": ["32768"]}},
        }
        for label, overrides in cases.items():
            with self.subTest(label):
                self.deliver(overrides, sns_id=f"sns-{label}")
                self.assert_untouched()

    def test_well_formed_tags_of_another_attempt_or_address_never_match(self):
        rid = str(self.log.pk)
        self.deliver({"tags": {"i2g_recipient_id": [rid], "i2g_delivery_attempt": ["2"]}}, sns_id="sns-a")
        self.assert_untouched()
        self.deliver({"destination": ["someone-else@example.com", 7]}, sns_id="sns-b")
        self.assert_untouched()

    def test_an_unknown_event_type_cannot_claim_by_tags(self):
        process_sns_envelope(
            {
                "Type": "Notification",
                "MessageId": "sns-unknown",
                "Message": json.dumps(
                    {
                        "eventType": "Subscription",
                        "mail": {
                            "messageId": "ses-inflight",
                            "destination": [ADDRESS],
                            "tags": {"i2g_recipient_id": [str(self.log.pk)], "i2g_delivery_attempt": ["1"]},
                        },
                    }
                ),
            }
        )
        self.log.refresh_from_db()
        self.assert_untouched()

    def test_an_event_without_a_message_id_is_skipped(self):
        with self.assertLogs("apps.mail.services.email_monitoring.ses_events.notification", "INFO") as logs:
            self.deliver({"messageId": ""})
        self.assert_untouched()
        self.assertIn("without messageId", logs.output[0])
