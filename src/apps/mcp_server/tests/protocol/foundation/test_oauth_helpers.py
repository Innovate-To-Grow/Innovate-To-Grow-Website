"""Bearer authentication and Origin checks, called directly (the endpoint tests cover them through /mcp)."""

from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from apps.mcp_server.services.oauth.bearer import authenticate, challenge
from apps.mcp_server.services.oauth.origins import origin_allowed
from apps.mcp_server.tests.helpers import make_admin, make_connection, make_token


class AuthenticateTests(TestCase):
    def setUp(self):
        self.owner = make_admin()
        self.connection = make_connection(self.owner)
        self.token = make_token(self.connection)

    def request(self, authorization=None):
        extra = {"HTTP_AUTHORIZATION": authorization} if authorization is not None else {}
        return RequestFactory().post("/mcp", **extra)

    def test_a_valid_token_yields_the_connection_and_its_owner(self):
        for scheme in ("Bearer", "bearer"):
            with self.subTest(scheme=scheme):
                self.assertEqual(authenticate(self.request(f"{scheme} {self.token}")), (self.connection, self.owner))

    def test_malformed_headers_are_refused(self):
        for header in (None, "", "Bearer", f"Bearer {self.token} extra", f"Token {self.token}"):
            with self.subTest(header=header):
                self.assertIsNone(authenticate(self.request(header)))


@override_settings(BACKEND_URL="https://api.example.edu/")
class ChallengeTests(SimpleTestCase):
    def test_the_challenge_points_at_the_protected_resource_metadata(self):
        metadata = 'resource_metadata="https://api.example.edu/.well-known/oauth-protected-resource/mcp"'
        self.assertEqual(challenge(), f'Bearer {metadata}, scope="mcp"')
        self.assertEqual(challenge("invalid_token"), f'Bearer error="invalid_token", {metadata}, scope="mcp"')


@override_settings(BACKEND_URL="https://api.example.edu")
class OriginTests(SimpleTestCase):
    def test_no_origin_is_a_server_side_client(self):
        self.assertTrue(origin_allowed(None))
        self.assertTrue(origin_allowed(""))

    def test_the_site_and_known_ai_clients_are_allowed(self):
        for origin in ("https://api.example.edu", "https://claude.ai", "https://chatgpt.com/"):
            with self.subTest(origin=origin):
                self.assertTrue(origin_allowed(origin))

    def test_other_origins_are_refused_unless_configured(self):
        self.assertFalse(origin_allowed("https://claude.ai.evil.example"))
        self.assertFalse(origin_allowed("http://claude.ai"))
        with override_settings(MCP_EXTRA_ALLOWED_ORIGINS=["http://localhost:5173"]):
            self.assertTrue(origin_allowed("http://localhost:5173"))
