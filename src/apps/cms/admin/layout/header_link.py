from django.contrib import admin

from apps.core.admin import BaseModelAdmin

from ...models import HeaderLink


@admin.register(HeaderLink)
class HeaderLinkAdmin(BaseModelAdmin):
    """The university links at the right of the header's blue bar (and in the phone menu)."""

    list_display = ("label", "url", "sort_order", "open_in_new_tab", "is_active", "updated_at")
    list_display_links = ("label",)
    list_editable = ("sort_order", "is_active")
    list_filter = ("is_active",)
    search_fields = ("label", "url")
    ordering = ("sort_order", "created_at")
    readonly_fields = ("created_at", "updated_at")

    fieldsets = (
        (
            None,
            {
                "fields": ("label", "url", "sort_order", "open_in_new_tab", "is_active"),
                "description": (
                    "Links shown at the right of the header's blue bar and in the phone menu, "
                    "lowest order first. Changes appear on the site within a few minutes."
                ),
            },
        ),
        ("Timestamps", {"fields": ("created_at", "updated_at")}),
    )
