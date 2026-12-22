"""Every message the site builds carries an origination Date (RFC 5322 §3.6).

SES, Exchange and Gmail stamp a missing Date on submission, but the SMTP provider hands the bytes to the relay as they
are, so mail sent through a relay that adds no missing headers went out without one (clients showed the receive time
or none, and spam filters score MISSING_DATE).
"""

import email
import email.policy
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from apps.core.services.email import EmailMessage, PermanentEmailDeliveryError
from apps.core.services.email.sending.mime import build_mime_message, transport_bytes
from apps.core.services.email.smtp import SMTPProvider

NOW = datetime(2026, 12, 2, 9, 30, 15, tzinfo=UTC)
MESSAGE = EmailMessage(subject="Hello", to=("pat@example.com",), text_body="Hi")


@patch("apps.core.services.email.sending.mime.timezone.now", return_value=NOW)
class DateHeaderTests(SimpleTestCase):
    def test_the_message_has_exactly_one_date_the_time_it_was_built(self, _now):
        parsed = email.message_from_bytes(
            transport_bytes(build_mime_message(MESSAGE, from_email="team@example.org")), policy=email.policy.default
        )

        self.assertEqual(len(parsed.get_all("Date")), 1)
        self.assertEqual(parsedate_to_datetime(parsed["Date"]), NOW)

    def test_a_caller_cannot_set_the_date(self, _now):
        message = EmailMessage(subject="Hello", to=("pat@example.com",), text_body="Hi", headers={"Date": "yesterday"})

        with self.assertRaisesMessage(PermanentEmailDeliveryError, "managed by the delivery service"):
            build_mime_message(message, from_email="team@example.org")

    def test_smtp_hands_the_relay_a_dated_message(self, _now):
        client = MagicMock()
        client.send_message.return_value = {}
        with patch("apps.core.services.email.smtp.smtplib.SMTP", return_value=client):
            SMTPProvider(host="smtp.example.org", port=587, from_email="team@example.org").send(MESSAGE)

        sent = client.send_message.call_args.args[0]
        self.assertEqual(parsedate_to_datetime(sent["Date"]), NOW)
