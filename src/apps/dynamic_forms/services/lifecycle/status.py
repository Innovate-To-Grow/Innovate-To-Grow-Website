"""What a form's status is right now, for respondents and admins.

The stored ``lifecycle_state`` (draft, published, closed, archived) combines with the schedule (``opens_at``,
``closes_at``, compared with the current time, timezone-aware) and the response cap (``max_responses`` against the
submitted responses) into one effective status. The submission service re-evaluates it under the form's row lock.
"""

from dataclasses import dataclass
from datetime import datetime

from django.utils import timezone

from ...constants import FormStatus, LifecycleState, ResponseStatus, StatusReason

STATUS_LABELS = dict(FormStatus.choices)


@dataclass(frozen=True)
class FormAvailability:
    status: str
    reason: str
    opens_at: datetime | None
    closes_at: datetime | None

    @property
    def is_open(self) -> bool:
        return self.status == FormStatus.OPEN

    @property
    def label(self) -> str:
        return STATUS_LABELS.get(self.status, self.status)


def count_submitted(form) -> int:
    from apps.dynamic_forms.models import DynamicFormResponse

    return DynamicFormResponse.objects.filter(form_id=form.pk, status=ResponseStatus.SUBMITTED).count()


def effective_status(form, *, now=None, submitted_count=None) -> FormAvailability:
    """Return the form's effective status. ``submitted_count`` avoids a query when the caller already counted."""

    def availability(status, reason=StatusReason.NONE):
        return FormAvailability(str(status), str(reason), form.opens_at, form.closes_at)

    if form.lifecycle_state == LifecycleState.ARCHIVED:
        return availability(FormStatus.ARCHIVED, StatusReason.ARCHIVED)
    if form.published_version_id is None or form.lifecycle_state == LifecycleState.DRAFT:
        return availability(FormStatus.DRAFT, StatusReason.UNPUBLISHED)
    if form.lifecycle_state == LifecycleState.CLOSED:
        return availability(FormStatus.CLOSED, StatusReason.MANUAL)
    now = now or timezone.now()
    if form.opens_at and now < form.opens_at:
        return availability(FormStatus.SCHEDULED, StatusReason.NOT_OPEN)
    if form.closes_at and now >= form.closes_at:
        return availability(FormStatus.CLOSED, StatusReason.DEADLINE)
    if form.max_responses:
        count = submitted_count if submitted_count is not None else count_submitted(form)
        if count >= form.max_responses:
            return availability(FormStatus.CLOSED, StatusReason.CAPACITY)
    return availability(FormStatus.OPEN)
