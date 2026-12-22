"""Every /mcp request needs a live token on an active connection whose owner is still an active Admin; anything else
is a 401 whose challenge sends the client to OAuth discovery."""

from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.core.tests.request_limits.helpers import isolate, limits_with
from apps.mcp_server.models import McpAccessToken, McpConnection
from apps.mcp_server.services.limits import register_limits
from apps.mcp_server.tests.helpers import McpTestClient, make_admin, make_connection, make_token

METADATA = 'resource_metadata="http://testserver/.well-known/oauth-protected-resource/mcp"'


@override_settings(BACKEND_URL="http://testserver")
class EndpointAuthTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_admin()
        self.connection = make_connection(self.owner)
        self.token = make_token(self.connection)

    def ping(self, token=None, **headers):
        return McpTestClient(token or self.token).post("ping", headers=headers)

    def ping_from(self, ip, token):
        body = '{"jsonrpc": "2.0", "id": 1, "method": "ping"}'
        auth = {"HTTP_AUTHORIZATION": f"Bearer {token}", "HTTP_MCP_PROTOCOL_VERSION": "2025-11-25"}
        return self.client.post("/mcp", data=body, content_type="application/json", REMOTE_ADDR=ip, **auth)

    def assert_unauthorized(self, response, *, error=True):
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"], "invalid_token")
        challenge = response["WWW-Authenticate"]
        self.assertTrue(challenge.startswith("Bearer "))
        self.assertIn(METADATA, challenge)
        self.assertIn('scope="mcp"', challenge)
        self.assertEqual('error="invalid_token"' in challenge, error)

    def test_a_valid_token_is_answered(self):
        response = self.ping()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"jsonrpc": "2.0", "id": 1, "result": {}})

    @override_settings(REQUEST_RATE_LIMITS_ENABLED=True)
    def test_two_bearers_on_one_campus_ip_have_independent_limits(self):
        isolate(self)
        register_limits()
        other = make_token(make_connection(self.owner))
        config = limits_with(scopes={})
        config["scopes"]["mcp"]["requests"] = 1
        with override_settings(REQUEST_RATE_LIMITS=config):
            self.assertEqual(self.ping().status_code, 200)
            self.assertEqual(self.ping().status_code, 429)
            self.assertEqual(self.ping(other).status_code, 200)
            self.assertEqual(self.client.get("/.well-known/oauth-authorization-server").status_code, 200)

    @override_settings(REQUEST_RATE_LIMITS_ENABLED=True)
    def test_anonymous_discovery_and_calls_share_their_own_aggregate_across_ips(self):
        isolate(self)
        register_limits()
        config = limits_with(scopes={})
        config["scopes"]["mcp-public"]["global_cap"] = 2
        with override_settings(REQUEST_RATE_LIMITS=config):
            self.assertEqual(self.client.get("/.well-known/oauth-authorization-server").status_code, 200)
            self.assert_unauthorized(self.client.post("/mcp"), error=False)
            response = self.client.get("/.well-known/oauth-protected-resource/mcp", REMOTE_ADDR="203.0.113.7")
            self.assertEqual(response.status_code, 429)
            self.assertEqual(self.ping().status_code, 200)

    @override_settings(REQUEST_RATE_LIMITS_ENABLED=True)
    def test_a_flood_without_a_live_token_never_uses_up_the_live_aggregate(self):
        # A-S3: made-up bearers (one fresh bucket each) and anonymous calls from many IPs filled the shared cap.
        isolate(self)
        register_limits()
        config = limits_with(scopes={})
        config["scopes"]["mcp"]["global_cap"] = 2
        with override_settings(REQUEST_RATE_LIMITS=config):
            for i in range(5):
                self.assert_unauthorized(self.ping_from(f"203.0.113.{i}", f"i2gmcp_at_made-up-{i}"))
                self.assert_unauthorized(self.client.post("/mcp", REMOTE_ADDR=f"198.51.100.{i}"), error=False)
            self.assertEqual(self.client.get("/.well-known/oauth-authorization-server").status_code, 200)
            self.assertEqual([self.ping().status_code for _ in range(3)], [200, 200, 429])

    @override_settings(REQUEST_RATE_LIMITS_ENABLED=True)
    def test_requests_without_a_live_token_count_per_ip(self):
        isolate(self)
        register_limits()
        config = limits_with(scopes={})
        config["scopes"]["mcp-public"]["requests"] = 2
        with override_settings(REQUEST_RATE_LIMITS=config):
            statuses = [self.ping(f"i2gmcp_at_made-up-{i}").status_code for i in range(3)]
            self.assertEqual(statuses, [401, 401, 429])
            self.assert_unauthorized(self.ping_from("203.0.113.9", "i2gmcp_at_other"))
            self.assertEqual(self.ping().status_code, 200)

    def test_no_token_gets_a_bare_challenge(self):
        response = self.client.post("/mcp", data="{}", content_type="application/json")

        self.assert_unauthorized(response, error=False)
        self.assertEqual(response["WWW-Authenticate"], f'Bearer {METADATA}, scope="mcp"')

    def test_an_unknown_token_or_another_scheme_is_invalid(self):
        self.assert_unauthorized(self.ping("i2gmcp_at_unknown"))
        response = self.client.post("/mcp", data="{}", content_type="application/json", HTTP_AUTHORIZATION="Basic x")
        self.assert_unauthorized(response)

    def test_an_expired_or_revoked_token_is_invalid(self):
        McpAccessToken.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assert_unauthorized(self.ping())

        McpAccessToken.objects.update(expires_at=timezone.now() + timedelta(hours=1), revoked_at=timezone.now())
        self.assert_unauthorized(self.ping())

    def test_a_revoked_or_expired_connection_ends_its_tokens(self):
        self.connection.revoke(reason="test")
        self.assert_unauthorized(self.ping())

        other = make_connection(self.owner, hours=-1)
        self.assert_unauthorized(self.ping(make_token(other)))

    def test_an_owner_who_is_no_longer_an_active_admin_is_refused_at_once(self):
        for change in ({"is_staff": False}, {"is_active": False}):
            with self.subTest(change=change):
                type(self.owner).objects.filter(pk=self.owner.pk).update(
                    **{"is_staff": True, "is_active": True, **change}
                )
                self.assert_unauthorized(self.ping())

    def test_a_token_for_another_resource_is_refused(self):
        McpConnection.objects.update(resource="https://elsewhere.example/mcp")

        self.assert_unauthorized(self.ping())
