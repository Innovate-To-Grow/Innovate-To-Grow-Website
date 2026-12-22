"""The answers a response held before an edit (by its respondent or an admin): one row per replaced snapshot."""

from django.conf import settings
from django.db import models

from apps.core.models import ProjectControlModel

from ..constants import EditorKind
from .response import DynamicFormResponse
from .version import DynamicFormVersion


class DynamicFormResponseRevision(ProjectControlModel):
    response = models.ForeignKey(DynamicFormResponse, on_delete=models.CASCADE, related_name="revisions")
    number = models.PositiveIntegerField()
    version = models.ForeignKey(DynamicFormVersion, on_delete=models.PROTECT, related_name="+")
    answers = models.JSONField(default=dict)
    edited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    editor_kind = models.CharField(max_length=12, choices=EditorKind.choices)

    class Meta:
        ordering = ["response", "-number"]
        verbose_name = "Dynamic Form Response Revision"
        constraints = [
            models.UniqueConstraint(fields=["response", "number"], name="dynamic_form_revision_number_unique"),
        ]

    def __str__(self):
        return f"Revision {self.number}"
