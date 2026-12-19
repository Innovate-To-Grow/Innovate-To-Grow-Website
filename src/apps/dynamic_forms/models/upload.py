"""A respondent's file: uploaded first as a temporary file bound to (form, version, field, principal), then attached
to the response it was submitted with. Stored privately under a generated key; ``original_name`` is only shown."""

from django.conf import settings
from django.db import models

from apps.core.models import ProjectControlModel

from ..constants import ScanStatus, UploadStatus
from ..storage import private_form_storage, upload_path
from .form import DynamicForm
from .response import DynamicFormResponse
from .version import DynamicFormVersion


class DynamicFormUpload(ProjectControlModel):
    form = models.ForeignKey(DynamicForm, on_delete=models.CASCADE, related_name="uploads")
    version = models.ForeignKey(DynamicFormVersion, on_delete=models.CASCADE, related_name="+")
    field_id = models.CharField(max_length=40)
    response = models.ForeignKey(
        DynamicFormResponse, on_delete=models.CASCADE, null=True, blank=True, related_name="uploads"
    )
    status = models.CharField(
        max_length=12, choices=UploadStatus.choices, default=UploadStatus.TEMPORARY, db_index=True
    )
    scan_status = models.CharField(max_length=14, choices=ScanStatus.choices, default=ScanStatus.NOT_SCANNED)
    quarantine_reason = models.CharField(max_length=200, blank=True, default="")
    member = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    guest_ref = models.CharField(max_length=64, blank=True, default="")
    source_ref = models.CharField(
        max_length=64, blank=True, default="", help_text="Keyed hash of the uploading client; cleared when attached."
    )
    original_name = models.CharField(max_length=255, help_text="Sanitized display name.")
    extension = models.CharField(max_length=10)
    content_type = models.CharField(max_length=100, help_text="Detected from the file content.")
    size = models.BigIntegerField()
    sha256 = models.CharField(max_length=64)
    file = models.FileField(storage=private_form_storage, upload_to=upload_path, max_length=255)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "Dynamic Form Upload"

    def __str__(self):
        return f"Upload {str(self.id)[:8]}"
