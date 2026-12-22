"""Per-form capabilities of an Admin (``apps.dynamic_forms.access``). Every Admin may list forms and read their
question design; everything else (editing, publishing, responses, exports, files, access) needs a grant here."""

from django.conf import settings
from django.db import models

from apps.core.models import ProjectControlModel

from .form import DynamicForm


class DynamicFormGrant(ProjectControlModel):
    form = models.ForeignKey(DynamicForm, on_delete=models.CASCADE, related_name="grants")
    member = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    capabilities = models.JSONField(default=list, blank=True)
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["form", "created_at"]
        verbose_name = "Dynamic Form Access Grant"
        constraints = [
            models.UniqueConstraint(fields=["form", "member"], name="dynamic_form_grant_unique_member"),
        ]

    def __str__(self):
        return f"Grant {str(self.id)[:8]}"
