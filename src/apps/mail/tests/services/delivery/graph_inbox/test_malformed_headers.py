"""A Graph message with a header the strict parser raises on still opens."""

from unittest.mock import MagicMock

from django.test import TestCase

from apps.mail.services.inbox.reading import graph_backend


def _fetch(headers: str):
    reader = MagicMock(mailbox="desk@example.org")
    reader.fetch_mime.return_value = (headers + "Subject: Hi\r\nTo: you@example.com\r\n\r\nbody\r\n").encode()
    return graph_backend.fetch_message(reader, "m1")


class MalformedHeaderTests(TestCase):
    def test_malformed_message_id_and_from_still_open(self):
        for message_id in ("<>", "<", "<a@", "<a@["):
            detail = _fetch(f"Message-ID: {message_id}\r\nFrom: Pat <pat@example.com>\r\n")
            # How the parser repairs a broken id differs between Python versions; the message must still open
            # with the raw id text (or its repair) rather than failing.
            self.assertTrue(detail["message_id"].startswith("<"))
            self.assertEqual(detail["from_email"], "pat@example.com")
        for sender in ("a@", '"', "a@[1.2.3.4"):
            detail = _fetch(f"From: {sender}\r\n")
            self.assertEqual(detail["subject"], "Hi")

    def test_malformed_reply_to_and_return_path(self):
        detail = _fetch("From: pat@example.com\r\nReply-To: a@\r\nReturn-Path: <a@\r\n")
        self.assertEqual(detail["from_email"], "pat@example.com")
