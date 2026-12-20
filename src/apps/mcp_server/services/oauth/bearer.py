"""Authenticating a request to /mcp from its bearer access token, and the 401 challenge that starts OAuth."""

from django.utils import timezone

from apps.core.utils.access import user_is_admin
from apps.mcp_server.models import McpAccessToken
from apps.mcp_server.models.secrets import hash_secret

from ..owners import NOT_ADMIN, revoke_owner_grants
from .urls import SCOPE, protected_resource_metadata_url, resource_url


def authenticate(request):
    """``(connection, owner)`` for a valid token, else None.

    Valid means: a token we issued (hash match), unrevoked and unexpired, for this resource, on an active connection
    whose owner is still an active Admin (re-checked on every request, so a demotion or deactivation applies at once,
    whatever path made it, and revokes the owner's grants for good: ``services.owners``).
    """
    parts = request.META.get("HTTP_AUTHORIZATION", "").split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = (
        McpAccessToken.objects.filter(token_hash=hash_secret(parts[1]))
        .select_related("connection", "connection__owner")
        .first()
    )
    if token is None or token.revoked_at is not None or timezone.now() >= token.expires_at:
        return None
    connection = token.connection
    if not connection.is_active or connection.resource != resource_url():
        return None
    owner = connection.owner
    if not user_is_admin(owner):
        revoke_owner_grants([owner.pk], reason=NOT_ADMIN)
        return None
    return connection, owner


def challenge(error: str = "") -> str:
    """The ``WWW-Authenticate`` value of a 401 from /mcp (RFC 9728 discovery)."""
    parts = [f'resource_metadata="{protected_resource_metadata_url()}"', f'scope="{SCOPE}"']
    if error:
        parts.insert(0, f'error="{error}"')
    return "Bearer " + ", ".join(parts)
