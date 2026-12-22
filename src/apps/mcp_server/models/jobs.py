from django.db import models

from apps.core.models import ProjectControlModel


class McpJobLink(ProjectControlModel):
    """A background job an MCP call queued or retried: the verifiable tie between the call log and the job.

    ``get_background_job_status`` reports whether a job came from one of the owner's own MCP calls, and the call log
    shows which jobs a call started. A link is deleted with its call or its job.
    """

    class Action(models.TextChoices):
        QUEUED = "queued", "Queued"
        RETRIED = "retried", "Retried"

    call = models.ForeignKey("mcp_server.McpCallLog", on_delete=models.CASCADE, related_name="job_links")
    job = models.ForeignKey("core.BackgroundJob", on_delete=models.CASCADE, related_name="+")
    action = models.CharField(max_length=10, choices=Action.choices)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "MCP job link"
        constraints = [models.UniqueConstraint(fields=["call", "job"], name="mcp_one_link_per_call_job")]

    def __str__(self):
        return f"{self.get_action_display()} job {self.job_id}"
