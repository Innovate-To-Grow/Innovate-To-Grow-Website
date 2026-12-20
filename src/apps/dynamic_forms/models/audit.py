"""Append-only audit trail of sensitive form actions (publishing, access changes, exports, downloads, deletions).

Rows keep ``form_ref`` and ``actor_label`` snapshots so they survive the deletion of the form or the actor, and
``details`` holds ids, counts and field names only: never answers, email addresses or file contents.
"""

from django.conf import settings
from django.db import models

from apps.core.models import ProjectControlModel

from ..constants import AuditAction
from .form import DynamicForm


class DynamicFormAuditEvent(ProjectControlModel):
    form = models.ForeignKey(DynamicForm, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    form_ref = models.UUIDField(null=True, blank=True, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    actor_label = models.CharField(max_length=200, blank=True, default="")
    action = models.CharField(max_length=40, choices=AuditAction.choices, db_index=True)
    target_ref = models.UUIDField(null=True, blank=True)
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Dynamic Form Audit Event"

    def __str__(self):
        return f"{self.get_action_display()} ({str(self.id)[:8]})"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Audit events are append-only.")
        super().save(*args, **kwargs)
