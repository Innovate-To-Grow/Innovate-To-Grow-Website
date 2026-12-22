from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import ProjectControlModel

AUTHORIZATION_REQUEST_TTL = timedelta(minutes=15)
AUTHORIZATION_CODE_TTL = timedelta(seconds=60)


def default_request_expiry():
    return timezone.now() + AUTHORIZATION_REQUEST_TTL


def default_code_expiry():
    return timezone.now() + AUTHORIZATION_CODE_TTL


class McpAuthorizationRequest(ProjectControlModel):
    """A validated ``/mcp/oauth/authorize`` request, held server-side while the Admin signs in and consents.

    Keeping it here lets the sign-in round trip carry a short ``next`` (the consent URL with this row's id) instead of
    the long authorize query string, and the consent POST can only approve exactly what was validated.
    """

    client_id = models.URLField(max_length=500)
    client_name = models.CharField(max_length=200, blank=True, default="")
    redirect_uri = models.URLField(max_length=500)
    state = models.CharField(max_length=500, blank=True, default="")
    code_challenge = models.CharField(max_length=128)
    resource = models.URLField(max_length=500)
    scope = models.CharField(max_length=200, blank=True, default="")
    expires_at = models.DateTimeField(default=default_request_expiry, db_index=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Authorization request from {self.client_name or self.client_id}"

    @property
    def is_expired(self) -> bool:
        return timezone.now() >= self.expires_at

    def try_complete(self) -> bool:
        """Atomically claim this request so one consent answers it once."""
        now = timezone.now()
        updated = type(self).objects.filter(pk=self.pk, completed_at__isnull=True).update(completed_at=now)
        if updated:
            self.completed_at = now
        return bool(updated)


class McpAuthorizationCode(ProjectControlModel):
    """A single-use, 60-second authorization code; only its SHA-256 hash is stored."""

    code_hash = models.CharField(max_length=64, unique=True, editable=False)
    connection = models.ForeignKey("mcp_server.McpConnection", on_delete=models.CASCADE, related_name="codes")
    member = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    code_challenge = models.CharField(max_length=128)
    redirect_uri = models.URLField(max_length=500)
    expires_at = models.DateTimeField(default=default_code_expiry)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"MCP authorization code for {self.connection_id}"

    @property
    def is_expired(self) -> bool:
        return timezone.now() >= self.expires_at

    def try_mark_used(self) -> bool:
        """Atomically burn the code: a conditional UPDATE lets exactly one exchange attempt win."""
        now = timezone.now()
        updated = type(self).objects.filter(pk=self.pk, used_at__isnull=True).update(used_at=now)
        if updated:
            self.used_at = now
        return bool(updated)
