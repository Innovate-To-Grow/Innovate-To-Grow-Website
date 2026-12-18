"""Retention of response drafts and of the audit trail (DESIGN 11). Submitted responses are never deleted here.

- A member's private draft goes 90 days after it was last saved, or once its form has been archived or closed (by
  hand or by its closing date) for 30 days.
- Audit events are kept two years.
"""

from django.db.models import Q

from apps.dynamic_forms.constants import (
    AUDIT_RETENTION,
    CLOSED_FORM_DRAFT_GRACE,
    RESPONSE_DRAFT_RETENTION,
    LifecycleState,
    ResponseStatus,
)
from apps.dynamic_forms.models import DynamicFormAuditEvent, DynamicFormResponse

from .batches import delete_in_batches


def stale_drafts(now):
    grace = now - CLOSED_FORM_DRAFT_GRACE
    stale = (
        Q(updated_at__lte=now - RESPONSE_DRAFT_RETENTION)
        | Q(form__lifecycle_state=LifecycleState.ARCHIVED, form__archived_at__lte=grace)
        | Q(form__lifecycle_state=LifecycleState.CLOSED, form__closed_at__lte=grace)
        | Q(form__closes_at__lte=grace)
    )
    return DynamicFormResponse.objects.filter(stale, status=ResponseStatus.DRAFT)


def delete_stale_drafts(*, now, dry_run=False, should_stop=None) -> int:
    return delete_in_batches(stale_drafts(now), dry_run=dry_run, should_stop=should_stop)


def delete_old_audit_events(*, now, dry_run=False, should_stop=None) -> int:
    old = DynamicFormAuditEvent.objects.filter(created_at__lt=now - AUDIT_RETENTION)
    return delete_in_batches(old, dry_run=dry_run, should_stop=should_stop)
