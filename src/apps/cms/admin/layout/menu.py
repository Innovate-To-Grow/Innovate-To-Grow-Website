from django.contrib import admin

from apps.core.admin import BaseModelAdmin

from ...models import Menu
from .route_options import build_route_editor_context


@admin.register(Menu)
class MenuAdmin(BaseModelAdmin):
    list_display = ("name", "display_name", "is_active", "items_count", "created_at")
    list_filter = ("is_active",)
    search_fields = ("display_name", "name")
    readonly_fields = ("created_at", "updated_at")
    change_form_template = "admin/cms/menu/change_form.html"

    fieldsets = (
        (None, {"fields": ("name", "display_name", "description", "is_active")}),
        ("Menu Items", {"fields": ("items",)}),
        ("Timestamps", {"fields": ("created_at", "updated_at")}),
    )

    # noinspection PyMethodMayBeStatic
    def _get_editor_context(self):
        """Build context with app routes and CMS pages for the menu editor."""
        return build_route_editor_context()

    def change_view(self, request, object_id, form_url="", extra_context=None):
        extra_context = {**(extra_context or {}), **self._get_editor_context()}
        return super().change_view(request, object_id, form_url, extra_context)

    def add_view(self, request, form_url="", extra_context=None):
        extra_context = {**(extra_context or {}), **self._get_editor_context()}
        return super().add_view(request, form_url, extra_context)

    def items_count(self, obj):
        """Count total items including children."""

        def count_items(items):
            # Rows saved before Menu.clean() checked the shape may hold non-object items or non-list children.
            if not isinstance(items, list):
                return 0
            count = 0
            for item in items:
                if isinstance(item, dict):
                    count += 1 + count_items(item.get("children"))
            return count

        return count_items(obj.items or [])

    items_count.short_description = "Items"

    def save_model(self, request, obj, form, change):
        """Keep optional metadata intact when an editor only changes links."""
        if change and form is not None:
            # Textarea input collapses both NULL and empty text to the same blank field.
            if "description" not in form.changed_data:
                obj.description = form.initial.get("description", obj.description)
            # Older open editor tabs did not include a display name control.
            if form.add_prefix("display_name") not in form.data:
                obj.display_name = form.initial.get("display_name", obj.display_name)
        if not obj.display_name:
            # Convert slug to title case (e.g., 'main_nav' -> 'Main Nav')
            obj.display_name = obj.name.replace("_", " ").replace("-", " ").title()
        super().save_model(request, obj, form, change)
