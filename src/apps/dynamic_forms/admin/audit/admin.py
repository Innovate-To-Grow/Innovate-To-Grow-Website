"""CMS → Dynamic Forms → Audit log: read-only, and only the events of forms where the user manages access.

Events keep ``form_ref`` and an actor label snapshot, so they stay readable after the form or the person is gone.
Details hold ids, counts and field names only and are shown as a short summary, never as a JSON widget.
"""

from django.contrib import admin
from django.db.models import Q
from unfold.decorators import display

from apps.core.admin import ReadOnlyModelAdmin

from ...access import can_use_forms_admin, forms_with_capability
from ...models import DynamicFormAuditEvent
from ..common import EMPTY, NoGenericExportMixin, details_summary, has, local_time, short_id


class ManagedFormFilter(admin.RelatedFieldListFilter):
    def field_choices(self, field, request, model_admin):
        forms = forms_with_capability(request.user, "manage_access").order_by("title")
        return [(form.pk, str(form)) for form in forms]


@admin.register(DynamicFormAuditEvent)
class DynamicFormAuditEventAdmin(NoGenericExportMixin, ReadOnlyModelAdmin):
    list_display = ("created_column", "action_column", "form_column", "actor_column", "details_column")
    list_filter = ("action", ("form", ManagedFormFilter))
    search_fields = ("actor_label",)
    search_help_text = "Search by the person's name."
    ordering = ("-created_at",)
    list_per_page = 50
    actions = ()
    fields = ("created_column", "action_column", "form_column", "actor_column", "target_column", "details_column")
    readonly_fields = fields

    def has_module_permission(self, request):
        return can_use_forms_admin(request.user)

    def has_view_permission(self, request, obj=None):
        if obj is None:
            return can_use_forms_admin(request.user)
        return obj.form_id is not None and has(request, obj.form, "manage_access")

    def get_queryset(self, request):
        managed = forms_with_capability(request.user, "manage_access").values("pk")
        queryset = super().get_queryset(request).select_related("form")
        return queryset.filter(Q(form__in=managed) | Q(form_ref__in=managed))

    def get_search_fields(self, request):
        match = getattr(request, "resolver_match", None)
        return () if match is not None and match.url_name == "autocomplete" else super().get_search_fields(request)

    @display(description="Time", ordering="created_at")
    def created_column(self, obj):
        return local_time(obj.created_at)

    @display(description="Action", ordering="action")
    def action_column(self, obj):
        return obj.get_action_display()

    @display(description="Form")
    def form_column(self, obj):
        if obj.form_id is not None:
            return obj.form.title
        return f"Deleted form ({short_id(obj.form_ref)})" if obj.form_ref else EMPTY

    @display(description="By", ordering="actor_label")
    def actor_column(self, obj):
        return obj.actor_label or EMPTY

    @display(description="Target")
    def target_column(self, obj):
        return short_id(obj.target_ref) or EMPTY

    @display(description="Details")
    def details_column(self, obj):
        return details_summary(obj.details)
