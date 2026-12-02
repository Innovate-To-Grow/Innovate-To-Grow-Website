"""The CSP report endpoint behind proxies (the client is the last X-Forwarded-For hop, not a spoofable first entry),
its fail-open on a cache outage, IPv6 report URLs and a malformed Content-Length."""

import importlib
import json
from unittest.mock import patch

from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings

from apps.core.middleware import csp_report
from apps.core.tests.request_limits.helpers import view_limit

# The package re-exports the view under the module's own name, so reach the module explicitly.
CSP_MODULE = importlib.import_module("apps.core.middleware.csp_report")
BODY = json.dumps({"csp-report": {"effective-directive": "img-src"}})
WARN = "apps.core.middleware.csp_report.logger.warning"


@view_limit(**{"view-csp-report": (1, 60)})
class CspReportIdentityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.factory = RequestFactory()

    def post(self, body=BODY, **meta):
        return csp_report(self.factory.post("/csp-report/", data=body, content_type="application/json", **meta))

    def logged_reports(self, *requests):
        with patch(WARN) as warn:
            for meta in requests:
                self.assertEqual(self.post(**meta).status_code, 204)
        return [call for call in warn.call_args_list if call.args[0].startswith("CSP violation")]

    @override_settings(NUM_PROXIES=1)
    def test_behind_a_proxy_a_spoofed_first_hop_does_not_escape_the_limit(self):
        reports = self.logged_reports(
            {"HTTP_X_FORWARDED_FOR": "198.51.100.1, 203.0.113.9"},
            {"HTTP_X_FORWARDED_FOR": "198.51.100.2, 203.0.113.9"},
        )
        self.assertEqual(len(reports), 1)

    @override_settings(NUM_PROXIES=1)
    def test_behind_a_proxy_different_clients_have_their_own_limit(self):
        reports = self.logged_reports(
            {"HTTP_X_FORWARDED_FOR": "203.0.113.9"},
            {"HTTP_X_FORWARDED_FOR": "203.0.113.10"},
        )
        self.assertEqual(len(reports), 2)

    @override_settings(NUM_PROXIES=1)
    def test_an_empty_forwarded_list_falls_back_to_the_peer_address(self):
        reports = self.logged_reports(
            {"HTTP_X_FORWARDED_FOR": " , ", "REMOTE_ADDR": "192.0.2.7"},
            {"HTTP_X_FORWARDED_FOR": ",", "REMOTE_ADDR": "192.0.2.7"},
        )
        self.assertEqual(len(reports), 1)

    def test_without_proxies_the_forwarded_header_is_ignored(self):
        reports = self.logged_reports(
            {"HTTP_X_FORWARDED_FOR": "198.51.100.1", "REMOTE_ADDR": "192.0.2.7"},
            {"HTTP_X_FORWARDED_FOR": "198.51.100.2", "REMOTE_ADDR": "192.0.2.7"},
        )
        self.assertEqual(len(reports), 1)

    def test_a_cache_outage_fails_open_and_is_logged(self):
        with (
            patch.object(CSP_MODULE.cache, "add", side_effect=ConnectionError("cache down")),
            patch("apps.core.middleware.csp_report.logger.exception") as failure,
        ):
            reports = self.logged_reports({}, {})

        self.assertEqual(len(reports), 2)
        self.assertIn("rate limit", failure.call_args.args[0])

    def test_an_ipv6_url_keeps_its_brackets_and_drops_the_query(self):
        body = json.dumps({"csp-report": {"blocked-uri": "https://[2001:db8::1]:8443/x?token=secret"}})
        with patch(WARN) as warn:
            self.post(body)

        self.assertIn("https://[2001:db8::1]:8443/x", warn.call_args.args)
        self.assertNotIn("secret", str(warn.call_args.args))

    def test_a_malformed_content_length_is_answered_without_logging_a_violation(self):
        # Django itself refuses to read the body of such a request; the public endpoint must still answer 204.
        with patch(WARN) as warn, patch("apps.core.middleware.csp_report.logger.exception") as failure:
            response = self.post(CONTENT_LENGTH="not-a-number")

        self.assertEqual(response.status_code, 204)
        self.assertFalse([c for c in warn.call_args_list if c.args[0].startswith("CSP violation")])
        failure.assert_called_once()
