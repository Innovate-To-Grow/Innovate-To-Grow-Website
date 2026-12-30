from django.contrib import admin

from apps.cms.models import AppPageContent
from apps.cms.models.content.layout.app_page_content import APP_PAGE_SECTIONS
from apps.core.admin import BaseModelAdmin


@admin.register(AppPageContent)
class AppPageContentAdmin(BaseModelAdmin):
    list_display = ("title", "page_address", "updated_at")
    search_fields = ("title", "route")
    fieldsets = (
        (
            "Page content",
            {
                "fields": ("route", "title", "intro", "meta_description"),
                "description": "Use {site_name}, {site_short_name} and {organization_name} in text below the title. "
                "On the schedule, the event's own name and description take precedence.",
            },
        ),
    )

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if not obj or obj.route not in APP_PAGE_SECTIONS:
            return fieldsets
        heading, fields = APP_PAGE_SECTIONS[obj.route]
        section = {"fields": fields}
        if obj.route in ("/past-projects", "/all-projects"):
            section["description"] = (
                "The placeholder and instructions appear in AI search. The empty message appears when "
                "the visitor closes every table."
            )
        elif obj.route in ("/current-projects", "/presenting-teams"):
            section["description"] = (
                "The empty list appears before teams are published. Use {past_projects_title} for the archive name."
            )
        return (*fieldsets, (heading, section))

    @admin.display(description="Page URL", ordering="route")
    def page_address(self, obj):
        return obj.route

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return (*fields, "route") if obj else fields
