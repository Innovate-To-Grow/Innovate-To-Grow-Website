"""A reusable form: its draft, its published version pointer, its schedule and its access policy.

The draft (``draft_schema``/``draft_settings``) is edited independently of what respondents see: they always get
``published_version``, an immutable ``DynamicFormVersion``. CMS pages reference a form by ``slug`` only (block data
``{"form_slug": ...}``), so the slug is frozen once the form was published or placed on a page.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxLengthValidator, RegexValidator
from django.db import models

from apps.core.models import ProjectControlModel

from ..constants import (
    CLOSED_MESSAGE_MAX_LENGTH,
    DESCRIPTION_MAX_LENGTH,
    SLUG_MAX_LENGTH,
    SLUG_MESSAGE,
    SLUG_RE,
    TITLE_MAX_LENGTH,
    AccessMode,
    LifecycleState,
)

_MEMBER = {"on_delete": models.SET_NULL, "null": True, "blank": True, "related_name": "+"}


class DynamicForm(ProjectControlModel):
    slug = models.SlugField(
        max_length=SLUG_MAX_LENGTH,
        unique=True,
        validators=[RegexValidator(SLUG_RE.pattern, SLUG_MESSAGE)],
        help_text="Portable reference used by CMS blocks and import/export. Frozen once published or placed on a page.",
    )
    title = models.CharField(max_length=TITLE_MAX_LENGTH)
    description = models.TextField(
        blank=True,
        default="",
        validators=[MaxLengthValidator(DESCRIPTION_MAX_LENGTH)],
        help_text="Plain text shown under the title.",
    )
    lifecycle_state = models.CharField(
        max_length=12, choices=LifecycleState.choices, default=LifecycleState.DRAFT, db_index=True
    )
    draft_schema = models.JSONField(default=dict, blank=True)
    draft_settings = models.JSONField(default=dict, blank=True)
    draft_revision = models.PositiveIntegerField(default=1, help_text="Optimistic concurrency token of the draft.")
    published_version = models.ForeignKey(
        "DynamicFormVersion", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    opens_at = models.DateTimeField(null=True, blank=True)
    closes_at = models.DateTimeField(null=True, blank=True)
    max_responses = models.PositiveIntegerField(null=True, blank=True)
    closed_message = models.TextField(
        blank=True, default="", validators=[MaxLengthValidator(CLOSED_MESSAGE_MAX_LENGTH)]
    )
    access_mode = models.CharField(max_length=16, choices=AccessMode.choices, default=AccessMode.PUBLIC)
    allowed_email_domains = models.JSONField(
        default=list,
        blank=True,
        help_text="Restricted forms: the member must own a verified email address in one of these domains.",
    )
    allow_standalone_page = models.BooleanField(default=True, help_text="Also serve the form at /forms/<slug>.")
    next_number = models.PositiveIntegerField(default=1, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, **_MEMBER)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, **_MEMBER)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, **_MEMBER)
    first_published_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "Dynamic Form"
        verbose_name_plural = "Dynamic Forms"

    def __str__(self):
        return self.title

    def clean_fields(self, exclude=None):
        # CMS blocks store the slug lower-cased and stripped; normalize before the field validators run.
        self.slug = str(self.slug or "").strip().lower()
        super().clean_fields(exclude=exclude)

    def clean(self):
        super().clean()
        from ..services.lifecycle.rules import form_field_errors

        errors = form_field_errors(self)
        if errors:
            raise ValidationError(errors)
