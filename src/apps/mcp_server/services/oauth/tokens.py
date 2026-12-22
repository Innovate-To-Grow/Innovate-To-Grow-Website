"""The token half of the flow: code exchange, refresh-token rotation and revocation (RFC 6749, 7636, 7009).

Every client is public, so possession is the only proof: a 384-bit single-use code bound to the PKCE verifier and
the redirect URI, or a rotating refresh token. A code is burned before any other check, so a wrong guess costs the
attacker the code. A refresh token presented a second time is a stolen copy (the real client already holds its
replacement), so that revokes the whole connection, unless it looks like a retry: the same client, within
``REFRESH_REUSE_GRACE`` of the first use, before the replacement has been used. A lost response or two workers
refreshing at once then gets ``invalid_grant`` without losing the grant; no second live pair is ever issued.
"""

import base64
import hashlib
from datetime import timedelta

from django.utils import timezone
from django.utils.crypto import constant_time_compare

from apps.core.utils.access import user_is_admin
from apps.mcp_server.models import McpAccessToken, McpAuthorizationCode, McpRefreshToken
from apps.mcp_server.models.secrets import generate_secret, hash_secret

from ..owners import NOT_ADMIN, revoke_owner_grants
from .errors import OAuthError
from .grants import resource_matches
from .urls import SCOPE

ACCESS_TOKEN_TTL = timedelta(hours=1)
REFRESH_REUSE_GRACE = timedelta(seconds=30)


def verify_pkce_s256(code_verifier: str, code_challenge: str) -> bool:
    """BASE64URL(SHA256(verifier)) == challenge (RFC 7636 §4.6), compared in constant time."""
    if not code_verifier or not code_challenge or not code_verifier.isascii():
        return False
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    expected = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return constant_time_compare(expected, code_challenge)


def _invalid_grant(description: str) -> OAuthError:
    return OAuthError("invalid_grant", description)


def _require(data, *names) -> None:
    missing = [name for name in names if not data.get(name)]
    if missing:
        raise OAuthError("invalid_request", "Missing parameter: " + ", ".join(missing) + ".")


def _check_grant(connection, data) -> None:
    """What both grant types re-check: the client, the audience, and that the grant and its owner are still good."""
    if data.get("client_id") != connection.client_id:
        raise _invalid_grant("The grant was issued to another client.")
    if data.get("resource") and not resource_matches(data["resource"]):
        raise OAuthError("invalid_target", "This authorization server only issues tokens for its own MCP URL.")
    if not connection.is_active:
        raise _invalid_grant("The connection has expired or was revoked.")
    if not user_is_admin(connection.owner):
        revoke_owner_grants([connection.owner_id], reason=NOT_ADMIN)
        raise _invalid_grant("The Admin who approved this connection can no longer use I2G Admin.")


def issue_tokens(connection) -> dict:
    """A new access + refresh token pair; neither outlives the connection."""
    now = timezone.now()
    access_expires = min(now + ACCESS_TOKEN_TTL, connection.expires_at)
    access, refresh = generate_secret("i2gmcp_at_"), generate_secret("i2gmcp_rt_")
    McpAccessToken.objects.create(token_hash=hash_secret(access), connection=connection, expires_at=access_expires)
    McpRefreshToken.objects.create(
        token_hash=hash_secret(refresh), connection=connection, expires_at=connection.expires_at
    )
    return {
        "access_token": access,
        "token_type": "Bearer",
        "expires_in": max(0, int((access_expires - now).total_seconds())),
        "refresh_token": refresh,
        "scope": SCOPE,
    }


def exchange_code(data) -> dict:
    _require(data, "code")
    code = (
        McpAuthorizationCode.objects.filter(code_hash=hash_secret(data["code"]))
        .select_related("connection", "connection__owner")
        .first()
    )
    if code is None:
        raise _invalid_grant("Unknown authorization code.")
    if not code.try_mark_used():
        code.connection.revoke(reason="Authorization code reused")
        raise _invalid_grant("The authorization code was already used.")
    if code.is_expired:
        raise _invalid_grant("The authorization code has expired.")
    _require(data, "redirect_uri", "code_verifier", "client_id")
    if not constant_time_compare(code.redirect_uri, data["redirect_uri"]):
        raise _invalid_grant("redirect_uri does not match the authorization request.")
    if not verify_pkce_s256(data["code_verifier"], code.code_challenge):
        raise _invalid_grant("The PKCE code_verifier does not match.")
    _check_grant(code.connection, data)
    return issue_tokens(code.connection)


def refresh(data) -> dict:
    _require(data, "refresh_token", "client_id")
    token = (
        McpRefreshToken.objects.filter(token_hash=hash_secret(data["refresh_token"]))
        .select_related("connection", "connection__owner")
        .first()
    )
    if token is None or token.revoked_at is not None:
        raise _invalid_grant("Unknown or revoked refresh token.")
    if token.used_at is not None or not token.try_mark_used():
        _reject_reuse(token, data)
    if timezone.now() >= token.expires_at:
        raise _invalid_grant("The refresh token has expired.")
    _check_grant(token.connection, data)
    return issue_tokens(token.connection)


def _reject_reuse(token, data) -> None:
    """A spent refresh token came back: refuse it, and revoke the connection unless it looks like a client retry."""
    token.refresh_from_db(fields=["used_at"])
    used_at = token.used_at
    retry = (
        used_at is not None
        and timezone.now() - used_at <= REFRESH_REUSE_GRACE
        and data.get("client_id") == token.connection.client_id
        and not McpRefreshToken.objects.filter(
            connection_id=token.connection_id, created_at__gte=used_at, used_at__isnull=False
        ).exists()
    )
    if retry:
        raise _invalid_grant("The refresh token was already used; use the refresh token issued with it.")
    token.connection.revoke(reason="Refresh token reused")
    raise _invalid_grant("The refresh token was already used; the connection has been revoked.")


def revoke(data) -> None:
    """Revoke the presented token if we know it (RFC 7009: unknown tokens are not an error).

    Revoking a refresh token ends the whole connection: it is how a client says "sign me out".
    """
    _require(data, "token")
    token_hash = hash_secret(data["token"])
    models = [McpAccessToken, McpRefreshToken]
    if data.get("token_type_hint") == "refresh_token":
        models.reverse()
    for model in models:
        token = model.objects.filter(token_hash=token_hash).select_related("connection").first()
        if token is None:
            continue
        if data.get("client_id") and data["client_id"] != token.connection.client_id:
            return
        model.objects.filter(pk=token.pk, revoked_at__isnull=True).update(revoked_at=timezone.now())
        if model is McpRefreshToken:
            token.connection.revoke(reason="Revoked by the client")
        return
