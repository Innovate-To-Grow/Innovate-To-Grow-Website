"""Header values with line breaks: a folded one is unfolded, any other is a Permanent failure, never a crash.

A reply in the admin inbox copies the References of a Gmail IMAP message raw, and nearly every threaded message folds
it over several lines. The default email policy refuses a line break in a header value with a bare ValueError, which
SES and SMTP raised past their error classification (a 500 on the reply page) and Graph and the Gmail API reported as
"could not be composed".
"""

import email
import email.policy
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase

from apps.core.models import AWSCredentialConfig
from apps.core.services.email import EmailMessage, PermanentEmailDeliveryError
from apps.core.services.email.gmail.client import compose
from apps.core.services.email.sending.mime import build_mime_message, transport_bytes
from apps.core.services.email.ses import SESProvider
from apps.core.services.email.smtp import SMTPProvider

IDS = ["<first@mail.example.com>", "<second@mail.example.org>", "<third@mail.example.com>"]
FOLDED = f"{IDS[0]}\r\n {IDS[1]}\n\t{IDS[2]}"
SENDER = "team@example.org"


def reply(**overrides):
    fields = {
        "subject": "Re: Project question",
        "to": ("pat@example.com",),
        "html_body": "<p>Thanks</p>",
        "headers": {"In-Reply-To": IDS[2], "References": FOLDED},
    }
    return EmailMessage(**{**fields, **overrides})


def parsed_references(raw: bytes) -> list[str]:
    return email.message_from_bytes(raw, policy=email.policy.default)["References"].split()


class FoldedHeaderValueTests(SimpleTestCase):
    def test_a_folded_value_is_unfolded(self):
        mime = build_mime_message(reply(), from_email=SENDER)

        self.assertNotIn("\n", mime["References"])
        self.assertEqual(parsed_references(transport_bytes(mime)), IDS)

    def test_the_gmail_api_composes_a_reply_with_folded_references(self):
        _message_id, payload = compose.encode(
            reply(),
            from_email=SENDER,
            from_name="",
            subject=SENDER,
            credential_mail="send",
            max_recipients=100,
            max_message_bytes=10_000_000,
        )

        self.assertEqual(parsed_references(payload), IDS)


class ProviderTests(TestCase):
    def setUp(self):
        cache.clear()
        AWSCredentialConfig.objects.create(
            name="AWS", is_active=True, access_key_id="AKID", secret_access_key="SECRET", default_region="us-west-2"
        )

    def test_ses_sends_a_reply_with_folded_references(self):
        client = MagicMock()
        client.send_raw_email.return_value = {"MessageId": "ses-1"}
        with patch("apps.core.services.email.ses.boto3.client", return_value=client):
            result = SESProvider(from_email=SENDER).send(reply())

        self.assertEqual(result.message_id, "ses-1")
        self.assertEqual(parsed_references(client.send_raw_email.call_args.kwargs["RawMessage"]["Data"]), IDS)

    def test_a_line_break_that_does_not_fold_is_a_permanent_failure_for_ses_and_smtp(self):
        broken = (
            reply(subject="Hello\u2028world"),
            reply(headers={"References": f"{IDS[0]}\r\nBcc: victim@example.org"}),
            reply(headers={"References": f"{IDS[0]}\rX-Injected: yes"}),
        )
        for message in broken:
            with (
                self.subTest(subject=message.subject, headers=message.headers),
                patch("apps.core.services.email.ses.boto3.client") as ses_client,
                patch("apps.core.services.email.smtp.smtplib.SMTP") as smtp,
            ):
                with self.assertRaisesMessage(PermanentEmailDeliveryError, "could not be composed for AWS SES"):
                    SESProvider(from_email=SENDER).send(message)
                with self.assertRaisesMessage(PermanentEmailDeliveryError, "could not be composed for SMTP"):
                    SMTPProvider(host="smtp.example.org", port=587, from_email=SENDER).send(message)
                ses_client.assert_not_called()
                smtp.assert_not_called()

    def test_any_composition_error_is_permanent_for_ses_and_smtp(self):
        providers = (
            ("ses", SESProvider(from_email=SENDER)),
            ("smtp", SMTPProvider(host="smtp.example.org", port=587, from_email=SENDER)),
        )
        for module, provider in providers:
            for error in (ValueError("bad value"), UnicodeEncodeError("ascii", "é", 0, 1, "not ascii")):
                with (
                    self.subTest(provider=module, error=type(error).__name__),
                    patch(f"apps.core.services.email.{module}.build_mime_message", side_effect=error),
                    self.assertRaisesMessage(PermanentEmailDeliveryError, "could not be composed"),
                ):
                    provider.send(reply())
