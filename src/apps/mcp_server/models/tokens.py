from django.db import models
from django.utils import timezone

from apps.core.models import ProjectControlModel


class McpAccessToken(ProjectControlModel):
    """A short-lived bearer token for ``/mcp`` (SHA-256 hash only). Valid while unrevoked, unexpired and while its
    connection is active; it never outlives the connection."""

    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    connection = models.ForeignKey("mcp_server.McpConnection", on_delete=models.CASCADE, related_name="access_tokens")
    expires_at = models.DateTimeField(db_index=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"MCP access token for {self.connection_id}"

    @property
    def is_valid(self) -> bool:
        return self.revoked_at is None and timezone.now() < self.expires_at


class McpRefreshToken(ProjectControlModel):
    """A rotating refresh token (SHA-256 hash only). Each use replaces it; presenting a used one again revokes the
    whole connection, since only a stolen copy would be replayed (a quick same-client retry is only refused, see
    ``services.oauth.tokens.REFRESH_REUSE_GRACE``)."""

    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    connection = models.ForeignKey("mcp_server.McpConnection", on_delete=models.CASCADE, related_name="refresh_tokens")
    expires_at = models.DateTimeField(db_index=True)
    used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"MCP refresh token for {self.connection_id}"

    def try_mark_used(self) -> bool:
        now = timezone.now()
        updated = (
            type(self).objects.filter(pk=self.pk, used_at__isnull=True, revoked_at__isnull=True).update(used_at=now)
        )
        if updated:
            self.used_at = now
        return bool(updated)
