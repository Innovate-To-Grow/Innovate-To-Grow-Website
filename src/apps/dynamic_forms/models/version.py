"""An immutable published snapshot of a form's questions and versioned settings.

Responses point at the version they were submitted against, so a version row never changes after it is created
(``save`` refuses updates) and is never deleted while a response uses it (``PROTECT`` on the response side).
"""

from django.conf import settings as django_settings
from django.db import models
from django.utils import timezone

from apps.core.models import ProjectControlModel

from .form import DynamicForm


class DynamicFormVersion(ProjectControlModel):
    form = models.ForeignKey(DynamicForm, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField()
    schema = models.JSONField(default=dict)
    settings = models.JSONField(default=dict)
    schema_digest = models.CharField(max_length=64, help_text="sha256 of the canonical JSON of the schema.")
    published_by = models.ForeignKey(
        django_settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    published_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["form", "-number"]
        verbose_name = "Dynamic Form Version"
        constraints = [
            models.UniqueConstraint(fields=["form", "number"], name="dynamic_form_version_number_unique"),
        ]

    def __str__(self):
        return f"Version {self.number}"

    def save(self, *args, **kwargs):
        if not self._state.adding and not getattr(self, "_allow_update", False):
            raise ValueError("A published form version is immutable; publish a new version instead.")
        super().save(*args, **kwargs)
