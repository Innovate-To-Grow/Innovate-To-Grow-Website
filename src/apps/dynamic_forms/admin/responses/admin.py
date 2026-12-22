"""CMS → Dynamic Forms → Responses.

Only responses of forms where the user holds ``view_responses`` are listed or opened; notes and the reviewed flag
are editable with ``review_responses`` (audited); deletion needs ``delete_responses`` and goes through an explicit,
audited confirmation that also removes the files. The answers are shown as submitted (never as a raw JSON widget).
Search covers the number, the respondent and the answer text; the generic autocomplete endpoint gets nothing.
"""

import uuid
from functools import partial

from django.contrib import admin
from django.db.models import Q
from django.urls import path
from django.utils import timezone

from apps.core.admin import BaseModelAdmin

from ...access import can_use_forms_admin, forms_with_capability
from ...constants import AuditAction
from ...models import DynamicFormResponse
from ...services.lifecycle import record
from ..attachments import attachment_view
from ..common import NoGenericExportMixin, has
from .actions import ResponseActionsMixin, capability_forms
from .columns import ResponseColumnsMixin, answer_columns
from .deletion import ResponseDeletionMixin
from .detail import answer_rows, response_facts
from .filters import (
    AttachmentsFilter,
    PermittedFormFilter,
    SourceFilter,
    StatusFilter,
    SubmittedDateFilter,
    VerificationFilter,
)
from .uploads import upload_action_view

INFO = "dynamic_forms_dynamicformresponse"
SEARCH_LIMIT = 200
ACTION_CAPABILITIES = {
    "mark_reviewed": "review_responses",
    "mark_unreviewed": "review_responses",
    "export_responses": "export_responses",
    "delete_selected_responses": "delete_responses",
}


@admin.register(DynamicFormResponse)
class DynamicFormResponseAdmin(
    ResponseActionsMixin, ResponseDeletionMixin, ResponseColumnsMixin, NoGenericExportMixin, BaseModelAdmin
):
    require_confirmation = False
    change_form_template = "admin/dynamic_forms/dynamicformresponse/change_form.html"
    base_list_display = (
        "number_column",
        "form_column",
        "submitted_column",
        "source_column",
        "version_column",
        "respondent_column",
        "verification_column",
        "attachments_column",
        "reviewed_column",
    )
    list_display = base_list_display
    list_filter = (
        ("form", PermittedFormFilter),
        StatusFilter,
        ("submitted_at", SubmittedDateFilter),
        SourceFilter,
        VerificationFilter,
        AttachmentsFilter,
        "reviewed",
    )
    list_filter_submit = True
    search_fields = ("respondent_label",)
    search_help_text = "Search by number, respondent or answer text."
    ordering = ("-submitted_at", "-created_at")
    list_per_page = 50
    actions = tuple(ACTION_CAPABILITIES)
    fieldsets = (("Review", {"fields": ("reviewed", "internal_notes")}),)

    # ------------------------------------------------------------------ access
    def has_module_permission(self, request):
        return can_use_forms_admin(request.user)

    def has_add_permission(self, request):
        return False

    def has_view_permission(self, request, obj=None):
        if obj is None:
            return can_use_forms_admin(request.user)
        return has(request, obj.form, "view_responses")

    def has_change_permission(self, request, obj=None):
        if obj is None:
            return can_use_forms_admin(request.user)
        return has(request, obj.form, "review_responses")

    def has_delete_permission(self, request, obj=None):
        if obj is None:
            return can_use_forms_admin(request.user)
        return has(request, obj.form, "delete_responses")

    def get_queryset(self, request):
        queryset = super().get_queryset(request).select_related("form", "version")
        return queryset.filter(form__in=forms_with_capability(request.user, "view_responses"))

    def get_actions(self, request):
        actions = super().get_actions(request)
        for name, capability in ACTION_CAPABILITIES.items():
            if name in actions and not capability_forms(request.user, capability).exists():
                actions.pop(name)
        return actions

    # ------------------------------------------------------------------ list
    def get_list_display(self, request):
        form = self._filtered_form(request)
        return (*self.base_list_display, *answer_columns(form)) if form is not None else self.base_list_display

    def _filtered_form(self, request):
        try:
            form_id = uuid.UUID(str(request.GET.get("form__id__exact", "")))
        except ValueError:
            return None
        return forms_with_capability(request.user, "view_responses").filter(pk=form_id).first()

    def get_search_fields(self, request):
        match = getattr(request, "resolver_match", None)
        if match is not None and match.url_name == "autocomplete":
            return ()
        return super().get_search_fields(request)

    def get_search_results(self, request, queryset, search_term):
        term = " ".join(str(search_term or "").split())[:SEARCH_LIMIT]
        if not term:
            return queryset, False
        condition = Q(respondent_label__icontains=term) | Q(search_text__icontains=term)
        number = term.removeprefix("#")
        if number.isdigit() and len(number) < 10:
            condition |= Q(number=int(number))
        return queryset.filter(condition), False

    # ------------------------------------------------------------------ pages
    def get_urls(self):
        wrap = self.admin_site.admin_view
        quarantine = partial(upload_action_view, self, name="quarantine")
        release = partial(upload_action_view, self, name="release")
        return [
            path(
                "attachments/<uuid:upload_id>/download/",
                wrap(attachment_view, cacheable=True),
                name=f"{INFO}_attachment",
            ),
            path("attachments/<uuid:upload_id>/quarantine/", wrap(quarantine), name=f"{INFO}_upload_quarantine"),
            path("attachments/<uuid:upload_id>/release/", wrap(release), name=f"{INFO}_upload_release"),
            *super().get_urls(),
        ]

    def render_change_form(self, request, context, add=False, change=False, form_url="", obj=None):
        if obj is not None:
            context.update(
                answer_rows=answer_rows(request, obj),
                response_facts=response_facts(obj),
                show_save_and_add_another=False,
                show_save_as_new=False,
            )
        return super().render_change_form(request, context, add, change, form_url, obj)

    def save_model(self, request, obj, form, change):
        changed = set(form.changed_data) & {"reviewed", "internal_notes"}
        if not changed:
            return
        if "reviewed" in changed:
            obj.reviewed_at = timezone.now() if obj.reviewed else None
            obj.reviewed_by = request.user if obj.reviewed else None
        obj.save(update_fields=["reviewed", "reviewed_at", "reviewed_by", "internal_notes", "updated_at"])
        if "reviewed" in changed:
            details = {"number": obj.number, "reviewed": obj.reviewed}
            record(AuditAction.RESPONSE_REVIEWED, actor=request.user, form=obj.form, target_ref=obj.pk, details=details)
        if "internal_notes" in changed:
            details = {"number": obj.number, "length": len(obj.internal_notes)}
            record(
                AuditAction.RESPONSE_NOTES_CHANGED,
                actor=request.user,
                form=obj.form,
                target_ref=obj.pk,
                details=details,
            )
