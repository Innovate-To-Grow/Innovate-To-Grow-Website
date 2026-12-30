"""
Menu model for organizing navigation items.

A Menu contains a JSON structure of navigation items that can be:
- App: Link to an internal app route (e.g. /, /event, /news)
- External: External URL
- Items can have children (submenus)
"""

from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import ProjectControlModel


def default_menu_items():
    """
    Default menu items structure.

    Each item has:
    - type: 'external' | 'app'
    - title: Display title
    - url: URL for the link
    - icon: Optional icon class
    - open_in_new_tab: Boolean
    - children: Nested items (for submenus)
    """
    return [{"type": "app", "title": "Home", "url": "/", "icon": "fa-home", "open_in_new_tab": False, "children": []}]


MENU_ITEM_TEXT_FIELDS = ("type", "title", "url", "icon")


def validate_menu_items(items, parent=None):
    """Raise ``ValidationError`` unless ``items`` is a list of menu-item objects, ``children`` nested alike.

    The public ``/layout/`` endpoint serves every active menu to the frontend, so a shape it cannot
    read (a bare string item, an object where ``children`` should be a list) is refused when it is written.
    """
    if not isinstance(items, list):
        where = f"{parent}: 'children'" if parent else "Menu items"
        raise ValidationError(f"{where} must be a JSON array of menu items.")
    for index, item in enumerate(items, start=1):
        label = f"{parent} > item {index}" if parent else f"Item {index}"
        if not isinstance(item, dict):
            raise ValidationError(f'{label} must be an object such as {{"title": "Home", "url": "/"}}.')
        for key in MENU_ITEM_TEXT_FIELDS:
            if key in item and not isinstance(item[key], str):
                raise ValidationError(f"{label}: '{key}' must be text.")
        if "open_in_new_tab" in item and not isinstance(item["open_in_new_tab"], bool):
            raise ValidationError(f"{label}: 'open_in_new_tab' must be true or false.")
        if item.get("children") is not None:
            validate_menu_items(item["children"], label)


class Menu(ProjectControlModel):
    """
    Menu container model.

    Stores navigation items as JSON for flexible editing.
    Examples: main navigation, footer links, sidebar menu.
    """

    # ------------------------------ Identification ------------------------------

    name = models.SlugField(max_length=100, unique=True, help_text="Machine-readable name (e.g. 'main_nav', 'footer').")
    display_name = models.CharField(max_length=200, blank=True, help_text="Auto-generated from name if not provided.")
    description = models.TextField(blank=True, null=True, help_text="Optional description of this menu's purpose.")

    # ------------------------------ Menu Items (JSON) ------------------------------

    items = models.JSONField(
        default=default_menu_items,
        help_text="JSON array of menu items. Each item can be an external link or app route.",
    )

    is_active = models.BooleanField(
        default=True,
        help_text="Only active menus are served to the frontend.",
    )

    # ------------------------------ Methods ------------------------------

    def __str__(self) -> str:
        return self.display_name or self.name

    def clean(self):
        super().clean()
        try:
            validate_menu_items(self.items)
        except ValidationError as exc:
            raise ValidationError({"items": exc.messages}) from exc

    class Meta:
        db_table = "cms_menu"
        ordering = ["name"]
        verbose_name = "Menu"
        verbose_name_plural = "Menus"
