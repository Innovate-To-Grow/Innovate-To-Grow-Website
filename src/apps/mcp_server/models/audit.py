from django.conf import settings
from django.db import models

from apps.core.models import ProjectControlModel


class McpCallLog(ProjectControlModel):
    """One ``tools/call`` an MCP client made, whatever its outcome. Written for every call, reads included."""

    class Status(models.TextChoices):
        SUCCESS = "success", "Success"
        ERROR = "error", "Error"
        DENIED = "denied", "Denied"
        CONFIRMATION_REQUIRED = "confirm", "Awaiting confirmation"
        RATE_LIMITED = "limited", "Rate limited"

    class Reversibility(models.TextChoices):
        NONE = "none", "No changes"
        FULL = "full", "Reversible"
        PARTIAL = "partial", "Partly reversible"
        IRREVERSIBLE = "irreversible", "Not reversible"

    connection = models.ForeignKey(
        "mcp_server.McpConnection", on_delete=models.SET_NULL, null=True, blank=True, related_name="calls"
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    tool = models.CharField(max_length=100, db_index=True)
    access = models.CharField(max_length=10, blank=True, default="", help_text="read, write or full.")
    arguments = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, db_index=True)
    result_summary = models.TextField(blank=True, default="")
    error_message = models.TextField(blank=True, default="")
    reversibility = models.CharField(max_length=12, choices=Reversibility.choices, default=Reversibility.NONE)
    side_effects = models.TextField(
        blank=True, default="", help_text="Effects outside the database a rollback cannot undo."
    )
    client_name = models.CharField(max_length=200, blank=True, default="")
    request_ip = models.GenericIPAddressField(null=True, blank=True)
    duration_ms = models.PositiveIntegerField(default=0)
    rolled_back_at = models.DateTimeField(null=True, blank=True)
    rolled_back_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "MCP call"
        verbose_name_plural = "MCP call log"

    def __str__(self):
        # "Call to …" so the admin's capfirst() breadcrumb does not turn a tool name into "Cms_delete_page".
        return f"Call to {self.tool} ({self.get_status_display()})"

    @property
    def can_roll_back(self) -> bool:
        return (
            self.status == self.Status.SUCCESS
            and self.rolled_back_at is None
            and self.reversibility in (self.Reversibility.FULL, self.Reversibility.PARTIAL)
        )


class McpChange(ProjectControlModel):
    """The database rows one call changed, before and after, so the call can be rolled back.

    ``before`` and ``after`` are lists of Django serializer records (``{"model", "pk", "fields"}``, many-to-many
    included) for the main object and the rows that change with it (inline children, cascade-deleted rows, CMS
    blocks). Rollback deletes what ``after`` has and ``before`` lacks, then saves every ``before`` record back.
    Snapshots hold full rows, so this table is never reachable through MCP or the assistant (see the safe_orm
    denylist) and its admin hides secret-looking fields.
    """

    class Operation(models.TextChoices):
        CREATE = "create", "Create"
        UPDATE = "update", "Update"
        DELETE = "delete", "Delete"
        ACTION = "action", "Admin action"

    call = models.ForeignKey(McpCallLog, on_delete=models.CASCADE, related_name="changes")
    operation = models.CharField(max_length=10, choices=Operation.choices)
    model_label = models.CharField(max_length=200, db_index=True)
    object_pk = models.CharField(max_length=255, blank=True, default="", db_index=True)
    object_repr = models.CharField(max_length=300, blank=True, default="")
    before = models.JSONField(default=list, blank=True)
    after = models.JSONField(default=list, blank=True)
    rolled_back_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "MCP change"

    def __str__(self):
        return f"{self.get_operation_display()} {self.model_label} {self.object_pk}"


class McpConfirmation(ProjectControlModel):
    """A pending destructive call: the preview was shown and this one-time code must come back with the exact same
    arguments (SHA-256 of both stored) within ten minutes before the call runs."""

    code_hash = models.CharField(max_length=64, unique=True, editable=False)
    connection = models.ForeignKey("mcp_server.McpConnection", on_delete=models.CASCADE, related_name="+")
    tool = models.CharField(max_length=100)
    arguments_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Confirmation for {self.tool}"
