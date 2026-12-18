"""Bulk actions of the responses list: mark reviewed / not reviewed (``review_responses``; submitted responses only)
and Export… (an intermediate page with the format choice that posts to the export request page; "select all N"
exports the filtered responses). Rows of forms where the user lacks the capability are left out, with a message.
Exporting needs ``view_responses`` and ``export_responses`` (DESIGN 12)."""

import json

from django.contrib import messages
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.contrib.admin.views.main import IGNORED_PARAMS, PAGE_VAR, SEARCH_VAR
from django.utils import timezone
from unfold.decorators import action

from ...access import forms_with_capability
from ...constants import AuditAction, ResponseStatus
from ...services.exports import available_formats
from ...services.exports.requests import exportable_forms
from ...services.lifecycle import record
from ..common import export_request_url, render_page, responses_url

EXPORT_TEMPLATE = "admin/dynamic_forms/dynamicformresponse/export_selected.html"
ONE_FORM = "Select responses of one form to export them together."
NO_SUBMITTED = "Only submitted responses can be exported; none were selected."
SKIPPED = "{count} selected response(s) were skipped: you cannot {verb} responses of their form."
# The list's own filters (``filters``) are described by value; other lookups in the query string (``?answers__…``
# may hold answer text) are only marked as applied, like the search text.
SUMMARY_PARAMS = (
    "form__id__exact",
    "status",
    "submitted_at_from",
    "submitted_at_to",
    "source",
    "verification",
    "attachments",
    "reviewed__exact",
)
SUMMARY_VALUE_LIMIT = 200


def capability_forms(user, capability):
    """The forms on which ``user`` may use ``capability`` (exporting also needs ``view_responses``)."""
    if capability == "export_responses":
        return exportable_forms(user)
    return forms_with_capability(user, capability)


def permitted(request, queryset, capability, verb):
    """The part of ``queryset`` on forms where the user holds ``capability`` (a warning names what was left out)."""
    allowed = queryset.filter(form__in=capability_forms(request.user, capability))
    skipped = queryset.count() - allowed.count()
    if skipped:
        messages.warning(request, SKIPPED.format(count=skipped, verb=verb))
    return allowed


def set_reviewed(request, queryset, reviewed: bool) -> int:
    changed = 0
    now = timezone.now()
    rows = permitted(request, queryset, "review_responses", "review").filter(status=ResponseStatus.SUBMITTED)
    rows = rows.exclude(reviewed=reviewed).select_related("form")
    for response in rows:
        response.reviewed = reviewed
        response.reviewed_at = now if reviewed else None
        response.reviewed_by = request.user if reviewed else None
        response.save(update_fields=["reviewed", "reviewed_at", "reviewed_by", "updated_at"])
        record(
            AuditAction.RESPONSE_REVIEWED,
            actor=request.user,
            form=response.form,
            target_ref=response.pk,
            details={"number": response.number, "reviewed": reviewed},
        )
        changed += 1
    return changed


def filter_summary(request, *, search: bool) -> dict:
    """The list filters as a flat description (parameters and values; never the search text, which may hold answers)."""
    summary = {key: request.GET[key][:SUMMARY_VALUE_LIMIT] for key in SUMMARY_PARAMS if request.GET.get(key)}
    if search and request.GET.get(SEARCH_VAR):
        summary["search"] = "applied"
    if set(request.GET) - {*SUMMARY_PARAMS, PAGE_VAR, *IGNORED_PARAMS}:
        summary["other_filters"] = "applied"
    return summary


class ResponseActionsMixin:
    @action(description="Mark as reviewed")
    def mark_reviewed(self, request, queryset):
        changed = set_reviewed(request, queryset, True)
        messages.success(request, f"{changed} response(s) marked as reviewed.")

    @action(description="Mark as not reviewed")
    def mark_unreviewed(self, request, queryset):
        changed = set_reviewed(request, queryset, False)
        messages.success(request, f"{changed} response(s) marked as not reviewed.")

    @action(description="Export…")
    def export_responses(self, request, queryset):
        """Show the format choice for the chosen rows; the page posts to the export request view."""
        rows = permitted(request, queryset, "export_responses", "export")
        form_ids = set(rows.values_list("form_id", flat=True).distinct())
        if len(form_ids) > 1:
            messages.error(request, ONE_FORM)
            return None
        ids = [str(pk) for pk in rows.filter(status=ResponseStatus.SUBMITTED).values_list("pk", flat=True)]
        if not ids:
            messages.error(request, NO_SUBMITTED)
            return None
        form = rows.first().form
        filtered = request.POST.get("select_across") == "1"
        return render_page(
            request,
            self,
            EXPORT_TEMPLATE,
            title="Export responses",
            selected_form=form,
            scope="filtered" if filtered else "selected",
            response_ids=ids,
            filter_summary=json.dumps(filter_summary(request, search=True)) if filtered else "",
            formats=available_formats(request.user, form),
            request_url=export_request_url(),
            cancel_url=responses_url(form.pk),
            selection=request.POST.getlist(ACTION_CHECKBOX_NAME),
        )
