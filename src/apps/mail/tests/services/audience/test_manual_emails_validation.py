"""Manual Emails: every entry is exactly one valid address, so suppression always sees each address."""

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.mail.models import EmailCampaign
from apps.mail.services.audience.converters import manual_emails_from_body


class ManualEmailsValidationTests(TestCase):
    def test_a_line_with_several_addresses_is_split(self):
        rows = manual_emails_from_body("a@example.com, b@example.org;c@example.net\nd@example.com")
        self.assertEqual(
            [r["email"] for r in rows], ["a@example.com", "b@example.org", "c@example.net", "d@example.com"]
        )

    def test_invalid_entries_are_never_queued(self):
        rows = manual_emails_from_body("a@example.com\nnot an address\nbob@example.org extra")
        self.assertEqual([r["email"] for r in rows], ["a@example.com"])

    def test_clean_rejects_invalid_lines(self):
        campaign = EmailCampaign(
            subject="Hi", body="<p>x</p>", audience_type="manual", manual_emails="a@example.com\nnope"
        )
        with self.assertRaises(ValidationError) as ctx:
            campaign.clean()
        self.assertIn("nope", str(ctx.exception))

    def test_clean_accepts_several_valid_addresses_on_a_line(self):
        campaign = EmailCampaign(
            subject="Hi", body="<p>x</p>", audience_type="manual", manual_emails="a@example.com, b@example.org"
        )
        campaign.clean()
