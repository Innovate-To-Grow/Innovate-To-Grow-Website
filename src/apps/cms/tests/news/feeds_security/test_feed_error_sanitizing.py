"""``FeedFetchError`` is persisted, so every detail it keeps must be stripped of secrets and noise."""

import io
from email.message import Message
from unittest.mock import MagicMock
from urllib.error import HTTPError

from django.test import SimpleTestCase

from apps.cms.services.news.feed_errors import (
    FeedFetchError,
    _akamai_reference_from_error,
    _header_value,
    _http_error_details,
    _sanitize_content_type,
    _sanitize_url,
)


def _http_error(body=b"", url="https://feeds.example.com/rss?token=secret", headers=None):
    return HTTPError(url, 403, "Forbidden", headers or Message(), io.BytesIO(body))


class SanitizeUrlTests(SimpleTestCase):
    def test_credentials_query_and_fragment_are_removed(self):
        self.assertEqual(
            _sanitize_url("https://user:pass@feeds.example.com:8443/rss?key=abc#frag"),
            "https://feeds.example.com:8443/rss",
        )
        self.assertEqual(_sanitize_url("http://feeds.example.com"), "http://feeds.example.com/")

    def test_ipv6_hosts_are_bracketed(self):
        self.assertEqual(_sanitize_url("http://[2001:db8::1]:8080/feed"), "http://[2001:db8::1]:8080/feed")

    def test_unusable_urls_are_redacted(self):
        for url in (
            "file:///etc/passwd",
            "javascript:alert(1)",
            "https:///nohost",
            "http://example.com:99999/",
            None,
            "http://[bad",
        ):
            with self.subTest(url=url):
                self.assertEqual(_sanitize_url(url), "<redacted-url>")

    def test_tabs_inside_the_url_are_dropped(self):
        self.assertEqual(_sanitize_url("https://example.com/a\tb"), "https://example.com/ab")


class FieldSanitizingTests(SimpleTestCase):
    def test_content_type_keeps_only_the_media_type(self):
        self.assertEqual(_sanitize_content_type("Text/HTML; charset=utf-8"), "text/html")
        self.assertEqual(_sanitize_content_type("<script>"), "")
        self.assertEqual(_sanitize_content_type(None), "")

    def test_header_value_tolerates_missing_or_odd_headers(self):
        self.assertEqual(_header_value(None, "Content-Type"), "")
        self.assertEqual(_header_value(object(), "Content-Type"), "")
        self.assertEqual(_header_value({"Content-Type": None}, "Content-Type"), "")
        self.assertEqual(_header_value({"Content-Type": "text/xml"}, "Content-Type"), "text/xml")

    def test_message_lists_only_present_details(self):
        error = FeedFetchError(
            status=None, final_url="https://example.com/rss", reason=None, retryable=True, attempts=2
        )
        self.assertEqual(str(error), "RSS feed fetch failed (url=https://example.com/rss, attempts=2)")
        self.assertEqual(error.reason, "")

    def test_reason_and_reference_are_flattened_and_capped(self):
        error = FeedFetchError(
            status=503,
            final_url="x",
            reason="line\none " + "r" * 400,
            akamai_reference="ref\n" * 100,
            retryable=False,
            attempts=1,
        )
        self.assertNotIn("\n", error.reason)
        self.assertEqual(len(error.reason), 300)
        self.assertLessEqual(len(error.akamai_reference), 200)
        self.assertIn("status=503, url=<redacted-url>", str(error))


class AkamaiReferenceTests(SimpleTestCase):
    def test_reference_formats(self):
        self.assertEqual(_akamai_reference_from_error(_http_error(b"<p>Reference&#32;#18.abc-1</p>")), "18.abc-1")
        self.assertEqual(
            _akamai_reference_from_error(_http_error(b"see https://errors.edgesuite.net/18.def.2 for help")), "18.def.2"
        )
        self.assertEqual(_akamai_reference_from_error(_http_error(b"<html>Access denied</html>")), "")

    def test_unreadable_body_yields_no_reference(self):
        error = MagicMock(read=MagicMock(side_effect=OSError("closed")))
        self.assertEqual(_akamai_reference_from_error(error), "")

    def test_http_error_details_drop_body_and_query(self):
        headers = Message()
        headers["Content-Type"] = "text/html; charset=UTF-8"
        details = _http_error_details(
            _http_error(b"secret body Reference #9.x", headers=headers), attempts=3, retryable=True
        )
        self.assertEqual(
            (details.status, details.final_url, details.content_type, details.akamai_reference, details.reason),
            (403, "https://feeds.example.com/rss", "text/html", "9.x", "Forbidden"),
        )
        self.assertNotIn("secret", str(details))
        self.assertTrue(details.retryable)
