"""Per-bearer counting for the ``mcp`` route scope and per-connection buckets for tool calls."""

import hashlib
from types import SimpleNamespace
from unittest.mock import patch

from django.core.cache import caches
from django.test import RequestFactory, SimpleTestCase, override_settings

from apps.core.services.request_limits.view_limits import ViewRate
from apps.mcp_server.services.limits import bearer_key, register_limits, tool_call_retry_after, tool_calls

CONNECTION = SimpleNamespace(pk="c1")


class BearerKeyTests(SimpleTestCase):
    def test_the_key_is_a_hash_of_the_bearer_token(self):
        request = RequestFactory().post("/mcp", HTTP_AUTHORIZATION="Bearer abc")
        self.assertEqual(bearer_key(request), hashlib.sha256(b"abc").hexdigest())

    def test_no_bearer_token_has_no_key(self):
        for header in ("", "Basic abc", "Bearer"):
            with self.subTest(header=header):
                self.assertIsNone(bearer_key(RequestFactory().post("/mcp", HTTP_AUTHORIZATION=header)))

    def test_registration_hands_the_resolver_to_the_limiter(self):
        with patch("apps.core.services.request_limits.register_identity_resolver") as register:
            register_limits()
        register.assert_called_once_with("mcp", bearer_key)


class ToolCallLimitTests(SimpleTestCase):
    def setUp(self):
        for cache in caches.all():
            cache.clear()
        clock = patch.object(tool_calls.context, "clock", return_value=1_000.0)
        clock.start()
        self.addCleanup(clock.stop)

    def calls(self, n, access="read"):
        return [tool_call_retry_after(CONNECTION, access) for _ in range(n)]

    def rate(self, requests, period=60):
        return patch.object(tool_calls, "view_rate", return_value=ViewRate(requests, period))

    def test_no_limit_when_the_scope_is_off(self):
        with patch.object(tool_calls, "view_rate", return_value=None) as view_rate:
            self.assertEqual(self.calls(3), [None, None, None])
        view_rate.assert_called_with("view-mcp-read")

    @override_settings(REQUEST_RATE_LIMITS_ENABLED=False)
    def test_with_the_limiter_off_the_whole_rate_applies_and_reads_and_writes_count_apart(self):
        with self.rate(2) as view_rate:
            self.assertEqual(self.calls(3), [None, None, 20])
            self.assertEqual(self.calls(1, "write"), [None])
        self.assertEqual(view_rate.call_args.args, ("view-mcp-write",))

    @override_settings(REQUEST_RATE_LIMITS_ENABLED=True)
    def test_without_a_shared_store_each_live_process_allows_its_share(self):
        with self.rate(4), patch.object(tool_calls.store, "mode", return_value="local"):
            with patch.object(tool_calls, "live_processes", return_value=2):
                self.assertEqual(self.calls(3, "full"), [None, None, 20])

    @override_settings(REQUEST_RATE_LIMITS_ENABLED=True)
    def test_the_share_is_at_least_one_call(self):
        with self.rate(1), patch.object(tool_calls.store, "mode", return_value="local"):
            with patch.object(tool_calls, "live_processes", return_value=5):
                self.assertEqual(self.calls(2), [None, 20])

    @override_settings(REQUEST_RATE_LIMITS_ENABLED=True)
    def test_a_shared_store_counts_the_whole_rate(self):
        with self.rate(2), patch.object(tool_calls.store, "mode", return_value=tool_calls.store.SHARED):
            with patch.object(tool_calls, "live_processes") as live:
                self.assertEqual(self.calls(3), [None, None, 20])
        live.assert_not_called()
