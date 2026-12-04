"""Route validation messages: page routes, redirect destinations and legacy redirect sources."""

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from apps.cms.services.routing.route_validation import (
    normalize_and_validate_cms_page_route,
    normalize_and_validate_legacy_source,
    normalize_and_validate_route,
)

FULL_URL = "Use a site-relative path, not a full URL."
QUERY = "Paths cannot include a query string or fragment."
BACKSLASH = "Paths cannot contain backslashes."
CONTROL = "Paths cannot contain control characters."
PROTOCOL_RELATIVE = "Protocol-relative paths are not allowed."
BAD_ENCODING = "Path contains invalid percent encoding."


class RouteValidationTestCase(SimpleTestCase):
    def assertRejected(self, validator, value, message):
        with self.subTest(validator=validator.__name__, value=value):
            with self.assertRaises(ValidationError) as raised:
                validator(value)
            self.assertEqual(raised.exception.messages, [message])


class PageRouteTests(RouteValidationTestCase):
    def test_unsafe_page_routes_are_rejected_with_a_specific_message(self):
        cases = {
            "/about\x00": CONTROL,
            "/about\x7f": CONTROL,
            "javascript:alert(1)": FULL_URL,
            " https://example.com/about": FULL_URL,
            "data:text/html,x": FULL_URL,
            "/about?x=1": QUERY,
            "/about#top": QUERY,
            "/about\\admin": BACKSLASH,
        }
        for value, message in cases.items():
            self.assertRejected(normalize_and_validate_cms_page_route, value, message)

    def test_valid_routes_are_normalized(self):
        self.assertEqual(normalize_and_validate_cms_page_route("  /about/team/  "), "/about/team")
        self.assertEqual(normalize_and_validate_cms_page_route(None), "/")


class RedirectDestinationTests(RouteValidationTestCase):
    def test_protocol_relative_destination_is_rejected_before_other_checks(self):
        for value in ("//evil.example/path", "  //evil.example"):
            self.assertRejected(normalize_and_validate_route, value, PROTOCOL_RELATIVE)

    def test_destination_reuses_page_route_rules(self):
        self.assertRejected(normalize_and_validate_route, "javascript:alert(1)", FULL_URL)
        self.assertRejected(normalize_and_validate_route, "/a\\b", BACKSLASH)
        self.assertEqual(normalize_and_validate_route("/target/"), "/target")


class LegacySourceTests(RouteValidationTestCase):
    def test_shape_checks(self):
        cases = {
            "/old\npath": CONTROL,
            "HTTPS://example.com/old": FULL_URL,
            "//example.com/old": PROTOCOL_RELATIVE,
            "/old?x": QUERY,
            "/old#x": QUERY,
            "/old\\x": BACKSLASH,
        }
        for value, message in cases.items():
            self.assertRejected(normalize_and_validate_legacy_source, value, message)

    def test_segment_decoding_checks(self):
        cases = {
            "/%ZZ": BAD_ENCODING,
            "/a%2": BAD_ENCODING,
            "/%FF": BAD_ENCODING,
            "/x/%2e%2E": "Dot path segments are not allowed.",
            "/x/.": "Dot path segments are not allowed.",
            "/x/%2F": "Encoded slash or backslash characters are not allowed.",
            "/x/%5C": "Encoded slash or backslash characters are not allowed.",
            "/x/%0A": CONTROL,
            "/a%20b": "Legacy path segments may use letters, numbers, dots, hyphens, underscores, tildes, or plus signs.",
            "/a<b": "Legacy path segments may use letters, numbers, dots, hyphens, underscores, tildes, or plus signs.",
        }
        for value, message in cases.items():
            self.assertRejected(normalize_and_validate_legacy_source, value, message)

    def test_valid_sources_are_decoded_and_collapsed(self):
        self.assertEqual(normalize_and_validate_legacy_source(" /Old//%7Euser/Page.html/ "), "/Old/~user/Page.html")
        self.assertEqual(normalize_and_validate_legacy_source(""), "/")
        self.assertEqual(normalize_and_validate_legacy_source(None), "/")
