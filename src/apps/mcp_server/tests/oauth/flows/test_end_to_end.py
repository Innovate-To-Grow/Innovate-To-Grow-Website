"""The whole connector setup as Claude.ai drives it: discovery, authorize, sign-in + consent, token, then /mcp."""

import html
import re
from urllib.parse import parse_qs, urlsplit

from django.test import TestCase

from apps.mcp_server.services.oauth.urls import resource_url
from apps.mcp_server.tests.helpers import CLAUDE_CIMD, McpTestClient, make_admin
from apps.mcp_server.tests.oauth.support import CLAUDE_REDIRECT, authorize_params, patch_fetch, pkce_pair


class EndToEndTests(TestCase):
    def setUp(self):
        patcher = patch_fetch()
        patcher.start()
        self.addCleanup(patcher.stop)
        self.admin = make_admin()

    def _approve(self, challenge: str) -> str:
        consent_url = self.client.get("/mcp/oauth/authorize", authorize_params(challenge))["Location"]
        self.assertEqual(self.client.get(consent_url)["Location"], f"/admin/login/?next={consent_url}")
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(consent_url).status_code, 200)
        response = self.client.post(
            consent_url, {"decision": "approve", "name": "Claude", "access_level": "write", "duration": "1h"}
        )
        target = html.unescape(re.search(r'content="0;url=([^"]+)"', response.content.decode()).group(1))
        self.assertTrue(target.startswith(CLAUDE_REDIRECT + "?"))
        return parse_qs(urlsplit(target).query)["code"][0]

    def test_authorize_consent_token_then_initialize(self):
        prm = self.client.get("/.well-known/oauth-protected-resource/mcp").json()
        self.assertEqual(prm["resource"], resource_url())
        verifier, challenge = pkce_pair()
        code = self._approve(challenge)
        tokens = self.client.post(
            "/mcp/oauth/token",
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": CLAUDE_REDIRECT,
                "code_verifier": verifier,
                "client_id": CLAUDE_CIMD,
                "resource": resource_url(),
            },
        ).json()
        mcp = McpTestClient(tokens["access_token"])
        response = mcp.post("initialize", {"protocolVersion": "2025-11-25", "clientInfo": {"name": "claude-ai"}})
        self.assertEqual(response.status_code, 200)
        self.assertIn("serverInfo", response.json()["result"])

        refreshed = self.client.post(
            "/mcp/oauth/token",
            {"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"], "client_id": CLAUDE_CIMD},
        ).json()
        self.assertEqual(McpTestClient(refreshed["access_token"]).post("ping").status_code, 200)

        self.client.post("/mcp/oauth/revoke", {"token": refreshed["refresh_token"], "client_id": CLAUDE_CIMD})
        self.assertEqual(McpTestClient(refreshed["access_token"]).post("ping").status_code, 401)
