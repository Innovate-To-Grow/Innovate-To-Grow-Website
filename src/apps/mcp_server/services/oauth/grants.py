"""The authorization half of the flow: validating ``/authorize`` and turning an approved consent into a grant.

Validation runs in two stages on purpose. First the client and its redirect URI: until both are known good, nothing
may be sent to the redirect URI (that would be an open redirect), so failures there are ``UntrustedRequestError``.
After that every problem is an ``OAuthError`` the view reports back to the client's own redirect URI.
"""

import re
from datetime import timedelta

from django.contrib.admin.models import ADDITION, LogEntry
from django.db import transaction
from django.utils import timezone

from apps.mcp_server.models import McpAuthorizationCode, McpAuthorizationRequest, McpConnection
from apps.mcp_server.models.secrets import generate_secret, hash_secret

from .cimd import OAuthClient, load_client
from .errors import OAuthError, UntrustedRequestError
from .redirects import match_redirect_uri
from .urls import resource_url

CODE_CHALLENGE_RE = re.compile(r"^[A-Za-z0-9._~-]{43,128}$")
ALLOWED_SCOPES = frozenset({"mcp", "offline_access"})
MAX_STATE_LENGTH = 500

DURATIONS = {
    "1h": ("1 hour", timedelta(hours=1)),
    "8h": ("8 hours", timedelta(hours=8)),
    "24h": ("24 hours", timedelta(hours=24)),
    "7d": ("7 days", timedelta(days=7)),
    "30d": ("30 days", timedelta(days=30)),
}
DEFAULT_DURATION = "24h"
REPLACED = "Replaced by a new connection from the same client"


def resolve_client(params) -> tuple[OAuthClient, str]:
    """The client and the (rebuilt) redirect URI of an authorize request, or ``UntrustedRequestError``."""
    client = load_client(params.get("client_id") or "")
    redirect_uri = match_redirect_uri(params.get("redirect_uri") or "", client.redirect_uris)
    if redirect_uri is None:
        raise UntrustedRequestError("The redirect_uri is not registered for this client.")
    return client, redirect_uri


def resource_matches(value: str) -> bool:
    """Whether a client's ``resource`` names this server (one trailing slash tolerated)."""
    return value in (resource_url(), resource_url() + "/")


def create_request(params, client: OAuthClient, redirect_uri: str) -> McpAuthorizationRequest:
    """Check the rest of the authorize parameters and hold the request server-side for the consent page."""
    if params.get("response_type") != "code":
        raise OAuthError("unsupported_response_type", "Only response_type=code is supported.")
    if params.get("code_challenge_method") != "S256":
        raise OAuthError("invalid_request", "PKCE with code_challenge_method=S256 is required.")
    challenge = params.get("code_challenge") or ""
    if not CODE_CHALLENGE_RE.match(challenge):
        raise OAuthError("invalid_request", "code_challenge must be 43-128 unreserved characters.")
    state = params.get("state") or ""
    if len(state) > MAX_STATE_LENGTH:
        raise OAuthError("invalid_request", "state is too long.")
    resource = params.get("resource")
    if resource is not None and not resource_matches(resource):
        raise OAuthError("invalid_target", "This authorization server only issues tokens for its own MCP URL.")
    scopes = (params.get("scope") or "").split()
    if any(scope not in ALLOWED_SCOPES for scope in scopes):
        raise OAuthError("invalid_scope", "The only supported scopes are mcp and offline_access.")
    return McpAuthorizationRequest.objects.create(
        client_id=client.client_id,
        client_name=client.name,
        redirect_uri=redirect_uri,
        state=state,
        code_challenge=challenge,
        resource=resource_url(),
        scope=" ".join(dict.fromkeys(scopes)),
    )


def default_connection_name(client_name: str) -> str:
    return f"{client_name[:100]} – {timezone.localdate():%Y-%m-%d}"


def replaced_connections(user, authorization):
    """The live connections ``user`` approved for this client and redirect URI, which approving ``authorization``
    replaces (D-16): reconnecting to change the level leaves no older grant alive. Claude.ai and Claude Code have
    different client ids, so each keeps its own connection."""
    return McpConnection.objects.filter(
        owner=user,
        client_id=authorization.client_id,
        redirect_uri=authorization.redirect_uri,
        revoked_at__isnull=True,
        expires_at__gt=timezone.now(),
    ).order_by("-created_at")


def approve(
    authorization,
    user,
    *,
    name,
    access_level,
    duration,
    allow_delivery=False,
    allow_sheet_sync=False,
    ip=None,
    user_agent="",
) -> str:
    """Create the connection an Admin just approved, revoke the ones it replaces, log it, and return a fresh one-time
    authorization code."""
    with transaction.atomic():
        replaced = list(replaced_connections(user, authorization).select_for_update())
        connection = McpConnection.objects.create(
            name=name,
            owner=user,
            client_id=authorization.client_id,
            client_name=authorization.client_name,
            redirect_uri=authorization.redirect_uri,
            resource=authorization.resource,
            access_level=access_level,
            allow_delivery=allow_delivery and access_level == McpConnection.AccessLevel.FULL,
            allow_sheet_sync=allow_sheet_sync and access_level == McpConnection.AccessLevel.FULL,
            expires_at=timezone.now() + DURATIONS[duration][1],
            created_ip=ip,
            user_agent=(user_agent or "")[:300],
        )
        for old in replaced:
            old.revoke(by=user, reason=REPLACED)
        message = f"Approved MCP connection for {authorization.client_name} ({DURATIONS[duration][0]})."
        if replaced:
            message += " Replaces: " + ", ".join(old.name for old in replaced) + "."
        LogEntry.objects.log_actions(
            user_id=user.pk, queryset=[connection], action_flag=ADDITION, change_message=message, single_object=True
        )
        raw_code = generate_secret("i2gmcp_ac_")
        McpAuthorizationCode.objects.create(
            code_hash=hash_secret(raw_code),
            connection=connection,
            member=user,
            code_challenge=authorization.code_challenge,
            redirect_uri=authorization.redirect_uri,
        )
    return raw_code
