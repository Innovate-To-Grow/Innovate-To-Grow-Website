"""Duplicate a form into a new, independent draft.

The copy gets its own id and slug and copies only the draft design (questions, settings) and the form's own options.
Responses, uploads, exports, versions, grants and the schedule are never copied. The person duplicating becomes the
owner with every capability.
"""

import copy

from django.db import transaction

from ...access import grant_all
from ...constants import SLUG_MAX_LENGTH, TITLE_MAX_LENGTH, AuditAction, LifecycleState
from .audit import record

COPIED_FIELDS = (
    "description",
    "access_mode",
    "allowed_email_domains",
    "allow_standalone_page",
    "closed_message",
    "max_responses",
)


def copy_slug(slug: str) -> str:
    """``<slug>-copy``, then ``<slug>-copy-2``, ``-copy-3``...: the first one that is free, within the slug limit."""
    from apps.dynamic_forms.models import DynamicForm

    number = 1
    while True:
        suffix = "-copy" if number == 1 else f"-copy-{number}"
        candidate = f"{slug[: SLUG_MAX_LENGTH - len(suffix)].rstrip('-')}{suffix}"
        if not DynamicForm.objects.filter(slug=candidate).exists():
            return candidate
        number += 1


def copy_title(title: str) -> str:
    suffix = " (Copy)"
    return f"{title[: TITLE_MAX_LENGTH - len(suffix)]}{suffix}"


def duplicate_form(form, actor):
    """Create and return the draft copy of ``form``."""
    from apps.dynamic_forms.models import DynamicForm

    with transaction.atomic():
        source = DynamicForm.objects.get(pk=form.pk)
        duplicate = DynamicForm(
            slug=copy_slug(source.slug),
            title=copy_title(source.title),
            lifecycle_state=LifecycleState.DRAFT,
            draft_schema=copy.deepcopy(source.draft_schema),
            draft_settings=copy.deepcopy(source.draft_settings),
            owner=actor,
            created_by=actor,
            updated_by=actor,
            **{field: copy.deepcopy(getattr(source, field)) for field in COPIED_FIELDS},
        )
        duplicate.save()
        if actor is not None:
            grant_all(duplicate, actor, granted_by=actor)
        record(
            AuditAction.FORM_DUPLICATED,
            actor=actor,
            form=duplicate,
            target_ref=source.pk,
            details={"source_form": str(source.pk), "slug": duplicate.slug},
        )
    return duplicate
