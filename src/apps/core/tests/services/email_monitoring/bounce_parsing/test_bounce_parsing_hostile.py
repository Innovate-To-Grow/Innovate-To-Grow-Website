"""Bounce reports are hostile input: malformed parts, unknown charsets, broken encoded words and garbage dates must
end in empty fields, never an exception."""

from django.test import SimpleTestCase

from apps.core.services.email.bounces.recording.dsn import parse_report

POSTMASTER = "From: postmaster@example.com\r\nTo: i2g@example.com\r\nMessage-ID: <ndr-1@example.com>\r\n"


def multipart(*parts: str, headers: str = POSTMASTER, report_type: str = "delivery-status") -> bytes:
    body = "".join(f"--B\r\n{part}\r\n" for part in parts)
    return (
        f"{headers}MIME-Version: 1.0\r\n"
        f'Content-Type: multipart/report; report-type={report_type}; boundary="B"\r\n\r\n{body}--B--\r\n'
    ).encode()


class HostileBounceReportTests(SimpleTestCase):
    def test_a_delivery_status_part_without_blocks_gives_no_recipients(self):
        raw = multipart("Content-Type: message/delivery-status\r\n\r\n")

        report = parse_report(raw)

        self.assertTrue(report.structured)
        self.assertEqual((report.recipients, report.reporting_mta, report.arrival_at), ((), "", None))

    def test_an_old_style_bounce_in_an_unknown_charset_has_no_status(self):
        raw = POSTMASTER + 'Content-Type: text/plain; charset="x-no-such-charset"\r\n\r\n550 5.1.1 user unknown\r\n'

        (recipient,) = parse_report(raw.encode()).recipients

        self.assertEqual((recipient.recipient, recipient.status, recipient.action), ("", "", ""))

    def test_an_old_style_bounce_without_a_status_line_or_text_part(self):
        for label, raw in (
            ("no status line", POSTMASTER + "Content-Type: text/plain\r\n\r\nSorry, it did not work.\r\n"),
            ("html only", POSTMASTER + "Content-Type: text/html\r\n\r\n<p>550 5.1.1 unknown</p>\r\n"),
        ):
            with self.subTest(label):
                (recipient,) = parse_report(raw.encode()).recipients
                self.assertEqual((recipient.status, recipient.diagnostic), ("", ""))

    def test_failed_recipients_are_read_from_x_failed_recipients_with_the_status_line(self):
        headers = "From: someone@example.com\r\nX-Failed-Recipients: a@example.com, b@example.com\r\n"
        raw = headers + "Content-Type: text/plain\r\n\r\nHello\r\nRemote said: 550 5.1.1 no such user\r\n"

        report = parse_report(raw.encode())

        self.assertEqual([row.recipient for row in report.recipients], ["a@example.com", "b@example.com"])
        self.assertEqual({row.status for row in report.recipients}, {"5.1.1"})
        self.assertEqual(report.recipients[0].diagnostic, "Remote said: 550 5.1.1 no such user")

    def test_returned_headers_in_an_unknown_charset_are_ignored(self):
        raw = multipart(
            "Content-Type: text/plain\r\n\r\n550 5.1.1 unknown",
            'Content-Type: text/rfc822-headers; charset="x-no-such-charset"\r\n\r\nMessage-ID: <orig@example.com>',
            report_type="other",
            headers=POSTMASTER + "In-Reply-To: <fallback@example.com>\r\n",
        )

        report = parse_report(raw)

        self.assertEqual(report.original_message_id, "<fallback@example.com>")

    def test_a_broken_encoded_subject_is_kept_raw_and_a_garbage_date_is_dropped(self):
        raw = (
            POSTMASTER + "Subject: Undeliverable: =?x-no-such-charset?q?Hello?=\r\n"
            "Date: not a date at all\r\nContent-Type: text/plain\r\n\r\n550 5.1.1 unknown\r\n"
        )

        report = parse_report(raw.encode())

        self.assertEqual(report.original_subject, "=?x-no-such-charset?q?Hello?=")
        self.assertIsNone(report.arrival_at)
