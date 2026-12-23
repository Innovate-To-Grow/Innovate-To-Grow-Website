"""Request an export: check the requester's capabilities, freeze the selection, audit, and start building it.

The selection is frozen in the same transaction that creates the row, and the job is queued in it too (or, without
the background worker, an in-process run starts once it commits), so an export never exists without its work and
never sees a response submitted after the request.
"""

from django.contrib.auth import get_user_model
from django.db import transaction

from apps.dynamic_forms.constants import AuditAction, ExportFormat, ExportScope, ExportStatus
from apps.dynamic_forms.models import DynamicFormExport
from apps.dynamic_forms.services.lifecycle import record

from .access import require_export_capabilities
from .dispatch import dispatch_export, export_dedupe_key
from .frozen import clean_filter_summary, freeze_response_ids

# Exports one person may have waiting or running at once; each holds the single-threaded worker for a while.
MAX_ACTIVE_PER_REQUESTER = 5
UNKNOWN_FORMAT = "Choose an export format."
UNKNOWN_SCOPE = "Choose which responses to export."
TOO_MANY_ACTIVE = (
    f"You already have {MAX_ACTIVE_PER_REQUESTER} exports waiting or running. Wait for one to finish, then try again."
)
ACTIVE_STATUSES = (ExportStatus.QUEUED, ExportStatus.RUNNING)


def active_export_count(actor) -> int:
    return DynamicFormExport.objects.filter(requested_by_id=actor.pk, status__in=ACTIVE_STATUSES).count()


def _validate(form, actor, fmt, scope) -> None:
    if fmt not in ExportFormat.values:
        raise ValueError(UNKNOWN_FORMAT)
    if scope not in ExportScope.values:
        raise ValueError(UNKNOWN_SCOPE)
    require_export_capabilities(actor, form, fmt)


def lock_requester_quota(actor) -> None:
    """Count the requester's active exports under a lock on their account row (call inside the transaction), so
    simultaneous requests cannot all see room and overshoot the limit together."""
    get_user_model()._base_manager.select_for_update().filter(pk=actor.pk).values_list("pk", flat=True).first()
    if active_export_count(actor) >= MAX_ACTIVE_PER_REQUESTER:
        raise ValueError(TOO_MANY_ACTIVE)


def request_export(
    *, form, actor, fmt, scope, response_ids=None, filter_summary=None, reviewed_ids=None
) -> DynamicFormExport:
    """Create and start an export of ``form``'s submitted responses.

    ``scope`` "all" takes every submitted response at this moment; "selected" and "filtered" take ``response_ids``
    intersected with the form's submitted responses (``filter_summary`` describes the filters, without answers).
    If an administrator reviewed the rows in advance, require the frozen selection to match that review.
    Raises ``PermissionDenied`` (missing ``export_responses``, or ``download_files`` for a ZIP) or ``ValueError``
    with a message safe to show.
    """
    _validate(form, actor, fmt, scope)
    with transaction.atomic():
        lock_requester_quota(actor)
        frozen = freeze_response_ids(form, scope, response_ids)
        if reviewed_ids is not None and frozen != reviewed_ids:
            raise ValueError("The reviewed selection changed. Review the responses again before exporting.")
        export = DynamicFormExport.objects.create(
            form=form,
            requested_by=actor,
            format=fmt,
            scope=scope,
            response_ids=frozen,
            filter_summary={} if scope == ExportScope.ALL else clean_filter_summary(filter_summary),
            status=ExportStatus.QUEUED,
            total=len(frozen),
        )
        record(
            AuditAction.EXPORT_REQUESTED,
            actor=actor,
            form=form,
            target_ref=export.pk,
            details={"format": fmt, "scope": scope, "responses": len(frozen)},
        )
        dispatch_export(export, dedupe_key=export_dedupe_key(export))
    return export
