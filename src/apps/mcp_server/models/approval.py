from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import ProjectControlModel


class McpApproval(ProjectControlModel):
    """A call an AI client may make only after an Admin approves it in I2G Admin (MCP Connections → Approvals).

    Every full-access tool needs one, and so does a write that deactivates or unpublishes a record, changes account
    status or widens an allowlist (``services.tools.core.approvals``). The first call stores this request, with the
    preview the Admin decides on, and changes nothing; the client gets nothing it could approve the call with. After
    an Admin approves, the same call (same connection, tool and exact arguments: ``arguments_hash``) runs once. Each
    step has ten minutes: a request nobody decides in time, or an approval nobody uses in time, lapses (deny by
    default). The row is the audit trail of the request, the decision and the run.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for an Admin"
        APPROVED = "approved", "Approved"
        DENIED = "denied", "Denied"
        USED = "used", "Approved and run"

    connection = models.ForeignKey(
        "mcp_server.McpConnection", on_delete=models.SET_NULL, null=True, blank=True, related_name="approvals"
    )
    tool = models.CharField(max_length=100, db_index=True)
    reason = models.CharField(max_length=500, blank=True, default="", help_text="Why the call needs an approval.")
    arguments = models.JSONField(default=dict, blank=True, help_text="As logged (secret-looking keys masked).")
    arguments_hash = models.CharField(max_length=64, db_index=True, editable=False)
    preview = models.JSONField(default=dict, blank=True, help_text="What the call would do, shown to the Admin.")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    expires_at = models.DateTimeField(db_index=True, help_text="When the current step (decision or run) lapses.")
    request_call = models.ForeignKey(
        "mcp_server.McpCallLog", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    used_at = models.DateTimeField(null=True, blank=True)
    execution_call = models.ForeignKey(
        "mcp_server.McpCallLog", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "MCP approval"
        verbose_name_plural = "MCP approvals"

    def __str__(self):
        return f"Approval of {self.tool}"

    @property
    def is_lapsed(self) -> bool:
        """A request nobody decided, or an approval nobody used, within its ten minutes."""
        live = self.status in (self.Status.PENDING, self.Status.APPROVED)
        return live and timezone.now() >= self.expires_at

    @property
    def is_open(self) -> bool:
        """Whether an Admin can still approve or deny it."""
        return self.status == self.Status.PENDING and not self.is_lapsed

    def state_label(self) -> str:
        return "Lapsed" if self.is_lapsed else self.get_status_display()
