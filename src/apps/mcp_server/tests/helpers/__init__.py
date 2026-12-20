"""Shared fixtures for mcp_server tests: an Admin, an approved connection with a live access token, an MCP client
that POSTs JSON-RPC to /mcp with that token, and an Admin's decision on a call's approval request."""

import json
from datetime import timedelta

from django.test import Client
from django.utils import timezone

from apps.authn.models import Member
from apps.mcp_server.models import McpAccessToken, McpApproval, McpConnection
from apps.mcp_server.models.secrets import generate_secret, hash_secret
from apps.mcp_server.services.oauth.urls import resource_url
from apps.mcp_server.services.tools.core import approvals

CLAUDE_CIMD = "https://claude.ai/oauth/mcp-oauth-client-metadata"


def decide(answer: dict, admin, *, approve=True) -> McpApproval:
    """Approve (or deny) the request a call answered with, as an Admin does in I2G Admin."""
    assert answer.get("status") == "approval_required", answer
    approval = McpApproval.objects.get(pk=answer["approval_id"])
    assert approvals.decide(approval, by=admin, approve=approve), "the request was no longer open"
    return approval


def make_admin(email="admin@example.com", **extra):
    return Member.objects.create_user(email=email, password="pw-Admin-123!", is_active=True, is_staff=True, **extra)


def make_connection(owner, *, access_level=McpConnection.AccessLevel.FULL, hours=24, **extra):
    values = {
        "name": "Test connection",
        "owner": owner,
        "client_id": CLAUDE_CIMD,
        "client_name": "Claude",
        "redirect_uri": "https://claude.ai/api/mcp/auth_callback",
        "resource": resource_url(),
        "access_level": access_level,
        "expires_at": timezone.now() + timedelta(hours=hours),
        **extra,
    }
    return McpConnection.objects.create(**values)


def make_token(connection, *, minutes=60) -> str:
    raw = generate_secret("i2gmcp_at_")
    McpAccessToken.objects.create(
        token_hash=hash_secret(raw), connection=connection, expires_at=timezone.now() + timedelta(minutes=minutes)
    )
    return raw


class McpTestClient:
    """POST JSON-RPC to /mcp as a connection."""

    def __init__(self, token: str, *, version: str = "2025-11-25"):
        self.token, self.version, self.client, self._id = token, version, Client(), 0

    def post(self, method: str, params: dict | None = None, *, notification=False, headers=None):
        message = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notification:
            self._id += 1
            message["id"] = self._id
        extra = {"HTTP_AUTHORIZATION": f"Bearer {self.token}", "HTTP_MCP_PROTOCOL_VERSION": self.version}
        for key, value in (headers or {}).items():
            extra["HTTP_" + key.upper().replace("-", "_")] = value
        return self.client.post("/mcp", data=json.dumps(message), content_type="application/json", **extra)

    def call(self, tool: str, arguments: dict | None = None) -> dict:
        """The ``result`` of a tools/call (a CallToolResult); fails the test on a protocol error."""
        response = self.post("tools/call", {"name": tool, "arguments": arguments or {}})
        body = response.json()
        assert "result" in body, body
        return body["result"]

    def call_json(self, tool: str, arguments: dict | None = None):
        """The decoded JSON text of a tools/call result, plus whether it is an error."""
        result = self.call(tool, arguments)
        text = result["content"][0]["text"]
        try:
            return json.loads(text), result["isError"]
        except ValueError:
            return text, result["isError"]
