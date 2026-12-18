"""CMS → Dynamic Forms: the forms list, the small add form and the builder page (Questions | Settings | Responses |
Preview).

Every Admin may list forms, create one (and becomes its owner with every capability) and open any builder; without
the ``edit`` capability the builder is read-only. Which Settings fields are editable follows the capability table:
questions, title, slug and draft settings need ``edit``; the live schedule, limits and closed message need
``publish``; the access fields need ``publish`` once the form has been published (``edit`` before). Draft saves have
no typed confirmation; lifecycle actions are POST pages of their own (``form_views``).
"""

from django.contrib import admin, messages
from django.contrib.admin.utils import flatten_fieldsets
from django.db.models import Count, Q
from django.http import HttpResponseRedirect

from apps.core.admin import BaseModelAdmin

from ...access import can_use_forms_admin
from ...constants import LifecycleState, ResponseStatus
from ...models import DynamicForm
from ...services.lifecycle import slug_is_locked
from ..common import NoGenericExportMixin, form_change_url, has, zone_label
from ..form_views import FormViewsMixin
from ..form_views.tools import object_tools
from .builder import builder_context, responses_context
from .change_form import DynamicFormChangeForm
from .changelist import FormChangeList, FormListColumnsMixin
from .displays import FormDisplaysMixin
from .draft_fields import SETTINGS_FIELDS
from .forms import DynamicFormAddForm
from .saving import save_builder_form, save_new_form

ADD_FIELDSETS = ((None, {"fields": ("title", "slug", "description", "access_mode", "allowed_email_domains")}),)
ACCESS_FIELDS = ("access_mode", "allowed_email_domains", "allow_standalone_page")
LIVE_FIELDS = ("opens_at", "closes_at", "max_responses", "closed_message")


@admin.register(DynamicForm)
class DynamicFormAdmin(FormViewsMixin, FormListColumnsMixin, FormDisplaysMixin, NoGenericExportMixin, BaseModelAdmin):
    require_confirmation = False
    form = DynamicFormChangeForm
    list_display = ("title", "status_badge", "responses_column", "pages_column", "updated_column", "links_column")
    list_display_links = ("title",)
    list_filter = ("lifecycle_state", "access_mode")
    search_fields = ("title", "slug")
    search_help_text = "Title or slug."
    ordering = ("-updated_at",)
    actions = ()
    save_as = False
    add_form_template = "admin/change_form.html"
    change_form_template = "admin/dynamic_forms/dynamicform/change_form.html"
    change_list_template = "admin/dynamic_forms/dynamicform/change_list.html"

    # --- Access ---------------------------------------------------------------------------------------------
    def has_module_permission(self, request):
        return can_use_forms_admin(request.user)

    def has_view_permission(self, request, obj=None):
        return can_use_forms_admin(request.user)

    def has_add_permission(self, request):
        return can_use_forms_admin(request.user)

    def has_change_permission(self, request, obj=None):
        if obj is None:
            return can_use_forms_admin(request.user)
        return self.can_edit(request, obj) or self.can_publish(request, obj)

    def has_delete_permission(self, request, obj=None):
        # The delete page itself explains when a form cannot be deleted (responses, files, pages) and offers Archive.
        return obj is not None and has(request, obj, "manage_access")

    def can_edit(self, request, obj) -> bool:
        return obj.lifecycle_state != LifecycleState.ARCHIVED and has(request, obj, "edit")

    def can_publish(self, request, obj) -> bool:
        return obj.lifecycle_state != LifecycleState.ARCHIVED and has(request, obj, "publish")

    def can_change_access(self, request, obj) -> bool:
        return self.can_publish(request, obj) if obj.published_version_id else self.can_edit(request, obj)

    # --- List -----------------------------------------------------------------------------------------------
    def get_changelist(self, request, **kwargs):
        return FormChangeList

    def get_queryset(self, request):
        submitted = Count("responses", filter=Q(responses__status=ResponseStatus.SUBMITTED))
        return super().get_queryset(request).annotate(submitted_count=submitted)

    # --- Forms ----------------------------------------------------------------------------------------------
    def get_fieldsets(self, request, obj=None):
        if obj is None:
            return ADD_FIELDSETS
        draft = SETTINGS_FIELDS if self.can_edit(request, obj) else ("draft_settings_summary",)
        return (
            (
                "Form",
                {
                    "fields": ("title", "slug", "description"),
                    "description": "Respondents see a new title or description with the next publish.",
                },
            ),
            ("Who can respond", {"fields": ACCESS_FIELDS}),
            (
                "Schedule and limits",
                {"fields": LIVE_FIELDS, "description": f"Times are in {zone_label()}. They apply immediately."},
            ),
            (
                "Responses and confirmation",
                {"fields": draft, "description": "Part of the draft: respondents get these with the next publish."},
            ),
            ("Status", {"fields": ("status_summary",)}),
        )

    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))
        if obj is None:
            return readonly
        readonly += ["status_summary", "draft_settings_summary"]
        if not self.can_edit(request, obj):
            readonly += ["title", "description"]
        if not self.can_edit(request, obj) or slug_is_locked(obj):
            readonly.append("slug")
        if not self.can_change_access(request, obj):
            readonly += list(ACCESS_FIELDS)
        if not self.can_publish(request, obj):
            readonly += list(LIVE_FIELDS)
        return readonly

    def get_prepopulated_fields(self, request, obj=None):
        return {"slug": ("title",)} if obj is None else {}

    def get_form(self, request, obj=None, change=False, **kwargs):
        if obj is None:
            kwargs["form"] = DynamicFormAddForm
            return super().get_form(request, obj, change, **kwargs)
        readonly = set(self.get_readonly_fields(request, obj))
        if not self.has_change_permission(request, obj):
            readonly |= set(flatten_fieldsets(self.get_fieldsets(request, obj)))
        if not self.can_edit(request, obj):
            # The draft settings are declared fields (always part of a ModelForm): without ``edit`` they are not
            # rendered, so they must leave the form too, or their required inputs would refuse every save.
            readonly |= set(SETTINGS_FIELDS)
        attrs = {name: None for name in DynamicFormChangeForm.declared_fields if name in readonly}
        attrs["can_edit"] = self.can_edit(request, obj)
        kwargs["form"] = type("DynamicFormChangeForm", (DynamicFormChangeForm,), attrs)
        return super().get_form(request, obj, change, **kwargs)

    # --- Saving ---------------------------------------------------------------------------------------------
    def save_model(self, request, obj, form, change):
        if change:
            save_builder_form(request, obj, form)
        else:
            save_new_form(request, obj)

    def response_add(self, request, obj, post_url_continue=None):
        self.message_user(request, "The form was created. Add its questions below.", messages.SUCCESS)
        return HttpResponseRedirect(form_change_url(obj.pk))

    def response_change(self, request, obj):
        self.message_user(request, f"“{obj}” was saved.", messages.SUCCESS)
        return HttpResponseRedirect(form_change_url(obj.pk))

    def render_change_form(self, request, context, add=False, change=False, form_url="", obj=None):
        if obj is not None and not add:
            form = context["adminform"].form
            context.update(builder_context(request, obj, form, can_edit=self.can_edit(request, obj)))
            context.update(responses_context(request, obj))
            context.update(df_tools=object_tools(request, obj), show_save_and_add_another=False)
        return super().render_change_form(request, context, add=add, change=change, form_url=form_url, obj=obj)
