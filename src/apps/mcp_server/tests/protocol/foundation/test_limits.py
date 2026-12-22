"""Per-live-token counting for the ``mcp`` route scope, and per-connection tool-call limits counted from the call log
(D-13: exact across processes, no shared cache needed)."""

import hashlib
from datetime import timedelta
from unittest.mock import patch

from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from apps.core.services.request_limits.classification.priority import registered_checks, registered_unproven_scopes
from apps.core.services.request_limits.view_limits import ViewRate
from apps.mcp_server.models import McpAccessToken, McpCallLog, McpConnection
from apps.mcp_server.services.limits import bearer_key, register_limits, tool_call_retry_after, tool_calls
from apps.mcp_server.services.limits.registration import has_live_token
from apps.mcp_server.tests.helpers import make_admin, make_connection, make_token

NOW = timezone.now()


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


class ToolCallLimitTests(TestCase):
    """Each check runs after its call's own log row was written, as the runner does."""

    def setUp(self):
        self.owner = make_admin()
        self.connection = make_connection(self.owner)

    def log(self, access="read", *, ago=0, status=McpCallLog.Status.SUCCESS, connection=None):
        call = McpCallLog.objects.create(
            connection=connection or self.connection, actor=self.owner, tool="t", access=access, status=status
        )
        McpCallLog.objects.filter(pk=call.pk).update(created_at=NOW - timedelta(seconds=ago))

    def check(self, access="read", requests=2, period=60):
        with patch.object(tool_calls, "view_rate", return_value=ViewRate(requests, period)):
            return tool_call_retry_after(self.connection, access, now=NOW)

    def test_no_limit_and_no_query_when_the_scope_is_off(self):
        self.log()
        with patch.object(tool_calls, "view_rate", return_value=None) as view_rate, self.assertNumQueries(0):
            self.assertIsNone(tool_call_retry_after(self.connection, "read", now=NOW))
        view_rate.assert_called_once_with("view-mcp-read")

    def test_calls_up_to_the_rate_pass_with_one_query(self):
        self.log(ago=30)
        self.log()  # the call being checked
        with self.assertNumQueries(1):
            self.assertIsNone(self.check())

    def test_one_call_over_waits_until_the_oldest_leaves_the_sliding_window(self):
        self.log(ago=50)
        self.log(ago=30)
        self.log()
        self.assertEqual(self.check(), 10)

    def test_further_over_waits_for_as_many_calls_to_leave(self):
        for ago in (55, 50, 30, 10, 0):
            self.log(ago=ago)
        self.assertEqual(self.check(), 30)  # 3 over: the third oldest (30 s ago) leaves in 30 s

    def test_reads_and_writes_count_apart_and_full_counts_as_a_write(self):
        self.log("write", ago=20)
        self.log("full", ago=10)
        self.log("read")
        self.assertIsNone(self.check("read", requests=1))
        self.assertEqual(self.check("write", requests=1), 40)
        with patch.object(tool_calls, "view_rate", return_value=None) as view_rate:
            tool_call_retry_after(self.connection, "full", now=NOW)
        view_rate.assert_called_once_with("view-mcp-write")

    def test_refused_calls_old_calls_and_other_connections_do_not_count(self):
        self.log(status=McpCallLog.Status.RATE_LIMITED, ago=5)
        self.log(ago=61)
        self.log(connection=make_connection(self.owner), ago=5)
        self.log()
        self.assertIsNone(self.check(requests=1))

    def test_failed_and_denied_calls_count(self):
        self.log(status=McpCallLog.Status.ERROR, ago=20)
        self.log(status=McpCallLog.Status.DENIED, ago=10)
        self.log()
        self.assertEqual(self.check(), 40)

    @override_settings(REQUEST_RATE_LIMITS_ENABLED=True)
    def test_the_whole_rate_applies_with_per_process_counters_and_many_processes(self):
        # R2-F-07: the cache-based counters allowed each process its share (ceil(30 / 4) = 8 writes a minute).
        for ago in range(30):
            self.log("write", ago=ago)
        with patch("apps.core.services.request_limits.runtime.store.mode", return_value="local"):
            with patch("apps.core.services.request_limits.enforcement.limiter.live_processes", return_value=4):
                self.assertIsNone(self.check("write", requests=30))
                self.log("write")
                self.assertEqual(self.check("write", requests=30), 31)  # the oldest (29 s ago) leaves in 31 s
