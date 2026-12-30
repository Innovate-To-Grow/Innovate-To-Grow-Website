from django.contrib import admin
from unfold.admin import StackedInline

from apps.cms.models import EventArchive, EventArchiveClass
from apps.core.admin import AppAccessInlineMixin, BaseModelAdmin


class ArchiveClassInline(AppAccessInlineMixin, StackedInline):
    model = EventArchiveClass
    extra = 0
    fields = (("display_order", "code", "label"), ("start_time", "slot_minutes", "order_count"), "track_labels")


@admin.register(EventArchive)
class EventArchiveAdmin(BaseModelAdmin):
    list_display = ("title", "route", "is_active", "updated_at")
    list_filter = ("is_active", "season")
    search_fields = ("title",)
    fieldsets = (
        (
            "Archive",
            {
                "fields": (("year", "season"), "title", "is_active"),
                "description": "The term determines the public URL and selects published projects from the catalog. "
                "Leave the class list empty to show only the projects table.",
            },
        ),
        ("Section titles", {"fields": ("schedule_heading", "projects_heading")}),
    )
    inlines = (ArchiveClassInline,)
