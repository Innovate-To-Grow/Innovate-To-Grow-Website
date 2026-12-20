"""Per-live-token counting for the ``mcp`` route scope and per-connection buckets for tool calls."""

import hashlib
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.core.cache import caches
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from apps.core.services.request_limits.classification.priority import registered_checks, registered_unproven_scopes
from apps.core.services.request_limits.view_limits import ViewRate
from apps.mcp_server.models import McpAccessToken, McpConnection
from apps.mcp_server.services.limits import bearer_key, register_limits, tool_call_retry_after, tool_calls
from apps.mcp_server.services.limits.registration import has_live_token
from apps.mcp_server.tests.helpers import make_admin, make_connection, make_token

CONNECTION = SimpleNamespace(pk="c1")


def bearer(value: str):
    return RequestFactory().post("/mcp", HTTP_AUTHORIZATION=f"Bearer {value}")


class BearerKeyTests(TestCase):
    def setUp(self):
        self.owner = make_admin()
        self.token = make_token(make_connection(self.owner))

    def test_the_key_is_a_hash_of_a_live_token(self):
        request = bearer(self.token)
        self.assertEqual(bearer_key(request), hashlib.sha256(self.token.encode()).hexdigest())
        self.assertTrue(has_live_token(request))

    def test_a_made_up_token_has_no_key_of_its_own(self):
        # A-S3: a key per made-up bearer let one client open endless buckets and fill the aggregate cap.
        request = bearer("i2gmcp_at_made-up")
        self.assertIsNone(bearer_key(request))
        self.assertFalse(has_live_token(request))

    def test_a_revoked_or_expired_token_or_connection_has_no_key(self):
        past = timezone.now() - timedelta(seconds=1)
        for model in (McpAccessToken, McpConnection):
            for field in ("revoked_at", "expires_at"):
                with self.subTest(model=model.__name__, field=field):
                    connection = make_connection(self.owner)
                    token = make_token(connection)
                    rows = McpConnection.objects.filter(pk=connection.pk)
                    if model is McpAccessToken:
                        rows = McpAccessToken.objects.filter(connection=connection)
                    rows.update(**{field: past})
                    self.assertIsNone(bearer_key(bearer(token)))
        self.assertIsNotNone(bearer_key(bearer(self.token)))

    def test_the_token_is_looked_up_once_per_request(self):
        request = bearer(self.token)
        with self.assertNumQueries(1):
            self.assertIsNotNone(bearer_key(request))
            self.assertTrue(has_live_token(request))

    def test_no_bearer_token_has_no_key_and_no_query(self):
        for header in ("", "Basic abc", "Bearer"):
            with self.subTest(header=header), self.assertNumQueries(0):
                self.assertIsNone(bearer_key(RequestFactory().post("/mcp", HTTP_AUTHORIZATION=header)))

    def test_registration_hands_the_resolver_and_the_check_to_the_limiter(self):
        with (
            patch("apps.core.services.request_limits.register_identity_resolver") as resolver,
            patch("apps.core.services.request_limits.register_priority_check") as check,
        ):
            register_limits()
        resolver.assert_called_once_with("mcp", bearer_key)
        check.assert_called_once_with("mcp", has_live_token, unproven="mcp-public")

    def test_the_running_app_counts_requests_without_a_live_token_apart(self):
        # A-S3: anonymous and stale-token requests never reach the aggregate cap live connections count in.
        self.assertIs(registered_checks()["mcp"], has_live_token)
        self.assertEqual(registered_unproven_scopes()["mcp"], "mcp-public")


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
