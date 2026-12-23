"""Fixtures for the OAuth tests: fake Claude and ChatGPT client metadata (no network), PKCE pairs, and ready-made
authorization requests and codes."""

import base64
import hashlib
import secrets
from unittest.mock import patch

from django.core.cache import cache

from apps.mcp_server.models import McpAuthorizationRequest
from apps.mcp_server.services.oauth import grants
from apps.mcp_server.services.oauth.urls import resource_url
from apps.mcp_server.tests.helpers import CLAUDE_CIMD

CLAUDE_REDIRECT = "https://claude.ai/api/mcp/auth_callback"
CODE_CIMD = "https://claude.ai/oauth/claude-code-client-metadata"
CLAUDE_DOCUMENT = {
    "client_id": CLAUDE_CIMD,
    "client_name": "Claude",
    "redirect_uris": [CLAUDE_REDIRECT],
    "token_endpoint_auth_method": "none",
}
CODE_DOCUMENT = {
    "client_id": CODE_CIMD,
    "client_name": "Claude Code",
    "redirect_uris": ["http://localhost/callback", "http://127.0.0.1/callback"],
}
CHATGPT_DOCUMENT = {
    "client_id": "https://chatgpt.com/oauth/client.json",
    "client_name": "ChatGPT",
    "redirect_uris": ["https://chatgpt.com/connector_platform_oauth_redirect"],
    "token_endpoint_auth_method": "private_key_jwt",
}
DOCUMENTS = {doc["client_id"]: doc for doc in (CLAUDE_DOCUMENT, CODE_DOCUMENT, CHATGPT_DOCUMENT)}


def fake_fetch(host, path):
    return DOCUMENTS[f"https://{host}{path}"]


def patch_fetch():
    """Serve the known metadata documents without touching the network."""
    cache.clear()
    return patch("apps.mcp_server.services.oauth.cimd.fetch_document", side_effect=fake_fetch)


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def authorize_params(challenge: str, **overrides) -> dict:
    params = {
        "response_type": "code",
        "client_id": CLAUDE_CIMD,
        "redirect_uri": CLAUDE_REDIRECT,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": "xyz",
        "resource": resource_url(),
        "scope": "mcp",
    }
    params.update(overrides)
    return {key: value for key, value in params.items() if value is not None}


def make_request(challenge: str = "c" * 43, **extra) -> McpAuthorizationRequest:
    values = {
        "client_id": CLAUDE_CIMD,
        "client_name": "Claude",
        "redirect_uri": CLAUDE_REDIRECT,
        "state": "xyz",
        "code_challenge": challenge,
        "resource": resource_url(),
        "scope": "mcp",
        **extra,
    }
    return McpAuthorizationRequest.objects.create(**values)


def make_code(owner, *, challenge: str, access_level="write", duration="24h", **extra) -> str:
    """Approve a fresh request as ``owner``; return the raw authorization code."""
    authorization = make_request(challenge, **extra)
    authorization.try_complete()
    return grants.approve(authorization, owner, name="Test", access_level=access_level, duration=duration)
