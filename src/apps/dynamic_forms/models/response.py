"""A response to a form: a member's private draft, or a submitted snapshot of answers.

``answers`` is a self-contained snapshot (question wording, option labels, verification state at submission), so a
response stays readable after the form, the member's profile or the source page change. ``__str__`` carries no
personal data: it reaches the Admin Log, which every Admin can read and which outlives deletions.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import ProjectControlModel

from ..constants import ResponseStatus, SourceKind
from .form import DynamicForm
from .version import DynamicFormVersion

_MEMBER = {"on_delete": models.SET_NULL, "null": True, "blank": True, "related_name": "+"}


class DynamicFormResponse(ProjectControlModel):
    form = models.ForeignKey(DynamicForm, on_delete=models.PROTECT, related_name="responses")
    version = models.ForeignKey(DynamicFormVersion, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=10, choices=ResponseStatus.choices, db_index=True)
    number = models.PositiveIntegerField(null=True, blank=True, help_text="Serial number within the form.")
    submitted_at = models.DateTimeField(null=True, blank=True, db_index=True)

    member = models.ForeignKey(settings.AUTH_USER_MODEL, **_MEMBER)
    member_ref = models.UUIDField(null=True, blank=True, help_text="The member's id, kept after the member is deleted.")
    respondent_label = models.CharField(max_length=300, blank=True, default="")
    guest_ref = models.CharField(max_length=64, blank=True, default="")

    answers = models.JSONField(default=dict, blank=True)
    search_text = models.TextField(
        blank=True, default="", editable=False, help_text="The answers' display text, for admin search."
    )

    source_kind = models.CharField(max_length=12, choices=SourceKind.choices, blank=True, default="")
    source_page = models.ForeignKey("cms.CMSPage", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    source_block_id = models.UUIDField(null=True, blank=True)
    source_sort_order = models.IntegerField(null=True, blank=True)
    source_route = models.CharField(max_length=200, blank=True, default="")
    source_title = models.CharField(max_length=300, blank=True, default="")

    submission_key = models.UUIDField(null=True, blank=True, help_text="Idempotency key sent by the client.")
    limit_key = models.CharField(max_length=128, null=True, blank=True)

    edit_until = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)

    reviewed = models.BooleanField(default=False, db_index=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, **_MEMBER)
    internal_notes = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-submitted_at", "-created_at"]
        verbose_name = "Dynamic Form Response"
        constraints = [
            models.UniqueConstraint(
                fields=["form", "number"],
                condition=Q(number__isnull=False),
                name="dynamic_form_response_number_unique",
            ),
            models.UniqueConstraint(
                fields=["form", "submission_key"],
                condition=Q(submission_key__isnull=False),
                name="dynamic_form_response_key_unique",
            ),
            models.UniqueConstraint(
                fields=["form", "limit_key"],
                condition=Q(status=ResponseStatus.SUBMITTED, limit_key__isnull=False),
                name="dynamic_form_response_limit_unique",
            ),
            models.UniqueConstraint(
                fields=["form", "member"],
                condition=Q(status=ResponseStatus.DRAFT, member__isnull=False),
                name="dynamic_form_response_one_draft",
            ),
        ]
        indexes = [
            models.Index(fields=["form", "status", "submitted_at"], name="dyn_form_resp_status_idx"),
            models.Index(fields=["form", "reviewed"], name="dyn_form_resp_reviewed_idx"),
        ]

    def __str__(self):
        return f"Response #{self.number or 'draft'}"

    def save(self, *args, **kwargs):
        """Keep ``search_text`` in step with ``answers`` (plain answer text only: never JSON keys or ids)."""
        from ..services.answers import search_text

        update_fields = kwargs.get("update_fields")
        if update_fields is None or "answers" in update_fields:
            self.search_text = search_text(self.answers) if self.status == ResponseStatus.SUBMITTED else ""
            if update_fields is not None:
                kwargs["update_fields"] = {*update_fields, "search_text"}
        super().save(*args, **kwargs)
