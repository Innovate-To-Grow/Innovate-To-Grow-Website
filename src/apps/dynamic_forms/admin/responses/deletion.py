"""Deleting responses (``delete_responses``): an explicit confirmation page with counts, then the rows, their
revisions and their uploaded files go. Each deletion is audited first (``response_deleted`` with the number and the
file count only). The upload rows go with their response (cascade); the stored files are then removed after the
transaction commits by the app's file cleanup (``services.exports.upkeep.files``, connected in ``ready()``).

The confirmation page posts back the exact responses it counted (also after "select all"), so a response that
arrived or started matching the filters meanwhile is never deleted unseen."""

from django.contrib import messages
from django.db import transaction
from django.db.models import Count
from unfold.decorators import action

from ...constants import AuditAction
from ...models import DynamicFormResponse, DynamicFormUpload
from ...services.lifecycle import record
from ..common import render_page
from .actions import permitted

TEMPLATE = "admin/dynamic_forms/dynamicformresponse/delete_selected.html"
CONFIRM_FIELD = "confirm_delete"
CONFIRM_WORD = "DELETE"
MAX_DELETE = 10_000
TOO_MANY = f"Delete at most {MAX_DELETE:,} responses at a time. Narrow the filters and try again."


def delete_responses(queryset, actor) -> tuple[int, int]:
    """Delete the responses of ``queryset`` with their uploads; ``(responses, files)`` deleted."""
    responses = list(queryset.select_related("form").annotate(file_count=Count("uploads")))
    if not responses:
        return 0, 0
    with transaction.atomic():
        for response in responses:
            record(
                AuditAction.RESPONSE_DELETED,
                actor=actor,
                form=response.form,
                target_ref=response.pk,
                details={"number": response.number, "status": response.status, "files": response.file_count},
            )
        DynamicFormResponse.objects.filter(pk__in=[response.pk for response in responses]).delete()
    return len(responses), sum(response.file_count for response in responses)


def counts(pks) -> dict:
    rows = DynamicFormResponse.objects.filter(pk__in=pks)
    by_form = rows.values("form__title").annotate(total=Count("id")).order_by("form__title")
    return {
        "responses": len(pks),
        "files": DynamicFormUpload.objects.filter(response__in=pks).count(),
        "forms": [(row["form__title"], row["total"]) for row in by_form],
    }


class ResponseDeletionMixin:
    @action(description="Delete selected responses…")
    def delete_selected_responses(self, request, queryset):
        rows = permitted(request, queryset, "delete_responses", "delete")
        if not rows.exists():
            messages.error(request, "Nothing to delete.")
            return None
        if request.POST.get(CONFIRM_FIELD) == CONFIRM_WORD:
            deleted, files = delete_responses(rows, request.user)
            messages.success(request, f"{deleted} response(s) and {files} file(s) were deleted.")
            return None
        pks = [str(pk) for pk in rows.values_list("pk", flat=True)[: MAX_DELETE + 1]]
        if len(pks) > MAX_DELETE:
            messages.error(request, TOO_MANY)
            return None
        return render_page(
            request,
            self,
            TEMPLATE,
            title="Delete responses",
            counts=counts(pks),
            selection=pks,
            action_name="delete_selected_responses",
            confirm_field=CONFIRM_FIELD,
            confirm_word=CONFIRM_WORD,
            wrong_word=CONFIRM_FIELD in request.POST,
        )

    def delete_model(self, request, obj):
        delete_responses(DynamicFormResponse.objects.filter(pk=obj.pk), request.user)

    def delete_queryset(self, request, queryset):
        delete_responses(queryset, request.user)
