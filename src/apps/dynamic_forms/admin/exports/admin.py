"""CMS → Dynamic Forms → Exports: each Admin sees only their own exports, of forms they may still export.

Exports are requested from a form's Responses tab or the responses list (``request/``), never added here. The list
and the detail page show live progress; the detail page offers download, retry (failed) and delete. Django's generic
"Export selected data" and bulk delete actions are removed: they would bypass the capability checks and the audit.
"""

from django.contrib import admin
from django.db.models import BooleanField, Case, Value, When
from django.urls import path

from apps.core.admin import BaseModelAdmin
from apps.core.services.request_limits import register_scope

from ...access import can_use_forms_admin, forms_with_capability
from ...models import DynamicFormExport
from ...services.exports.requests import exportable_forms, is_requester
from ..common import NoGenericExportMixin
from . import displays, views
from .request_view import request_view

# Heavy or polled routes get their own request-limit scopes (registered with the routes, so they always exist).
ROUTE_SCOPES = {
    "request": {"POST": "staff-bulk", "*": "staff-admin"},
    "download": "staff-bulk",
    "status": "staff-polling",
}
DETAIL_FIELDS = (
    "form_title",
    "format",
    "scope",
    "selection",
    "status_column",
    "error",
    "filename",
    "size_display",
    "omissions_display",
    "created_at",
    "started_at",
    "completed_at",
    "expires_at",
)


@admin.register(DynamicFormExport)
class DynamicFormExportAdmin(NoGenericExportMixin, BaseModelAdmin):
    require_confirmation = False
    list_display = ("form_title", "format", "selection", "status_column", "created_at", "expires_at")
    list_display_links = ("form_title",)
    list_filter = ("status", "format")
    ordering = ("-created_at",)
    fields = DETAIL_FIELDS
    readonly_fields = DETAIL_FIELDS
    change_form_outer_after_template = "admin/dynamic_forms/dynamicformexport/detail_actions.html"

    class Media:
        js = ("admin/js/poll-backoff.js", "dynamic_forms/js/exports/status.js")

    def has_module_permission(self, request):
        return can_use_forms_admin(request.user)

    def has_view_permission(self, request, obj=None):
        return can_use_forms_admin(request.user) and (obj is None or is_requester(obj, request.user))

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return obj is not None and is_requester(obj, request.user)

    def get_queryset(self, request):
        queryset = super().get_queryset(request).select_related("form")
        if not can_use_forms_admin(request.user):
            return queryset.none()
        exportable = exportable_forms(request.user).values("pk")
        with_files = list(forms_with_capability(request.user, "download_files").values_list("pk", flat=True))
        flag = Case(When(form_id__in=with_files, then=Value(True)), default=Value(False), output_field=BooleanField())
        return queryset.filter(requested_by_id=request.user.pk, form_id__in=exportable).annotate(
            **{displays.FILES_FLAG: flag}
        )

    def get_urls(self):
        prefix = f"{self.opts.app_label}_{self.opts.model_name}"
        wrap = self.admin_site.admin_view
        custom = [
            path("request/", wrap(self.request_view), name=f"{prefix}_request"),
            path("<uuid:export_id>/status/", wrap(views.status_view), name=f"{prefix}_status"),
            path("<uuid:export_id>/download/", wrap(views.download_view), name=f"{prefix}_download"),
            path("<uuid:export_id>/retry/", wrap(views.retry_view), name=f"{prefix}_retry"),
        ]
        for name, scope in ROUTE_SCOPES.items():
            register_scope(f"admin:{prefix}_{name}", scope)
        return custom + super().get_urls()

    def render_change_form(self, request, context, add=False, change=False, form_url="", obj=None):
        # The worker can finish mid-request. Render actions and fields from the same snapshot.
        context["export_actions"] = displays.detail_actions(obj) if obj is not None else {}
        return super().render_change_form(request, context, add, change, form_url, obj)

    def request_view(self, request):
        return request_view(self, request)

    def delete_view(self, request, object_id, extra_context=None):
        return views.delete_view(self, request, object_id)

    @admin.display(description="Form", ordering="form__title")
    def form_title(self, obj):
        return obj.form.title

    @admin.display(description="Responses")
    def selection(self, obj):
        return displays.selection_text(obj)

    @admin.display(description="Status")
    def status_column(self, obj):
        return displays.status_widget(obj)

    @admin.display(description="Size")
    def size_display(self, obj):
        return displays.size_text(obj.size) if obj.size else "—"

    @admin.display(description="Omitted files")
    def omissions_display(self, obj):
        return displays.omissions_text(obj)
