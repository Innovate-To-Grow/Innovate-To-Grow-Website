"""A requested response export (CSV, XLSX or ZIP). The selection is frozen at request time in ``response_ids``; the
file is private, downloadable by its requester only, and expires."""

from django.conf import settings
from django.db import models

from apps.core.models import ProjectControlModel

from ..constants import ExportFormat, ExportScope, ExportStatus
from ..storage import export_path, private_form_storage
from .form import DynamicForm


class DynamicFormExport(ProjectControlModel):
    form = models.ForeignKey(DynamicForm, on_delete=models.CASCADE, related_name="exports")
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    format = models.CharField(max_length=20, choices=ExportFormat.choices)
    scope = models.CharField(max_length=10, choices=ExportScope.choices)
    response_ids = models.JSONField(default=list, blank=True, help_text="Response ids frozen at request time.")
    filter_summary = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=ExportStatus.choices, default=ExportStatus.QUEUED, db_index=True)
    processed = models.PositiveIntegerField(default=0)
    total = models.PositiveIntegerField(default=0)
    file = models.FileField(storage=private_form_storage, upload_to=export_path, max_length=255, blank=True)
    filename = models.CharField(max_length=255, blank=True, default="")
    size = models.BigIntegerField(default=0)
    error = models.CharField(max_length=300, blank=True, default="")
    omissions = models.JSONField(default=list, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Dynamic Form Export"

    def __str__(self):
        return f"Export {self.format} {str(self.id)[:8]}"
