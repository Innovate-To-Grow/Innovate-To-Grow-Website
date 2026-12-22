from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import ProjectControlModel

# Record last_used_at at most this often, so authenticating a call does not write on every request.
LAST_USED_THROTTLE_SECONDS = 60


class McpConnection(ProjectControlModel):
    """One AI client's grant to act in I2G Admin as one Admin, created when that Admin approves it.

    The Admin signs in to I2G Admin on the consent page and picks how long the grant lasts and what it may do. Every
    token the client holds hangs off this row: revoking it, or letting it expire, ends them all. The connection acts
    with exactly its owner's admin permissions, never more; ``access_level`` can only narrow them. Edits that are not
    destructive need ``write``; anything destructive needs ``full`` and, call by call, an Admin's approval in I2G
    Admin (``McpApproval``).
    """

    class AccessLevel(models.TextChoices):
        READ = "read", "Read only"
        WRITE = "write", "Read and edit"
        FULL = "full", "Read, edit and destructive (each approved in I2G Admin)"

    name = models.CharField(max_length=120)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mcp_connections")
    client_id = models.URLField(max_length=500, help_text="The client's OAuth identity (its metadata document URL).")
    client_name = models.CharField(max_length=200, blank=True, default="")
    redirect_uri = models.URLField(max_length=500)
    resource = models.URLField(max_length=500, help_text="The MCP URL the grant is for (the token audience).")
    access_level = models.CharField(max_length=10, choices=AccessLevel.choices, default=AccessLevel.READ)
    # db_default: during a rolling deploy the previous release still inserts connections, without this column.
    allow_delivery = models.BooleanField(
        default=False, db_default=False, verbose_name="Allow campaign sends and registration sheet sync"
    )
    # A separate opt-in, so a grant approved before these tools existed never gains them.
    allow_sheet_sync = models.BooleanField(
        default=False, db_default=False, verbose_name="Allow Google Sheet syncs and background job retries"
    )
    expires_at = models.DateTimeField(db_index=True)
    revoked_at = models.DateTimeField(null=True, blank=True, db_index=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    revoke_reason = models.CharField(max_length=200, blank=True, default="")
    last_used_at = models.DateTimeField(null=True, blank=True)
    last_client_info = models.JSONField(default=dict, blank=True)
    created_ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "MCP connection"
        verbose_name_plural = "MCP connections"

    def __str__(self):
        return self.name

    @property
    def is_revoked(self) -> bool:
        return self.revoked_at is not None

    @property
    def is_expired(self) -> bool:
        return timezone.now() >= self.expires_at

    @property
    def is_active(self) -> bool:
        return not self.is_revoked and not self.is_expired

    def allows(self, level: str) -> bool:
        """Whether this grant's access level covers a tool needing ``level`` (read < write < full)."""
        order = [self.AccessLevel.READ, self.AccessLevel.WRITE, self.AccessLevel.FULL]
        return order.index(self.access_level) >= order.index(level)

    def revoke(self, *, by=None, reason: str = "") -> bool:
        """End the grant now; returns False when it was already revoked."""
        now = timezone.now()
        updated = (
            type(self)
            .objects.filter(pk=self.pk, revoked_at__isnull=True)
            .update(revoked_at=now, revoked_by=by, revoke_reason=reason[:200], updated_at=now)
        )
        if updated:
            self.revoked_at, self.revoked_by, self.revoke_reason = now, by, reason[:200]
        return bool(updated)

    def touch(self, client_info: dict | None = None) -> None:
        now = timezone.now()
        fresh = self.last_used_at and (now - self.last_used_at).total_seconds() < LAST_USED_THROTTLE_SECONDS
        if fresh and not client_info:
            return
        changes = {"last_used_at": now}
        if client_info:
            changes["last_client_info"] = client_info
        type(self).objects.filter(pk=self.pk).update(**changes)
        self.last_used_at = now
