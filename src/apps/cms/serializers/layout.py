from rest_framework import serializers

from ..models import (
    FooterContent,
    HeaderLink,
    Menu,
)


class MenuSerializer(serializers.ModelSerializer):
    """Serializer for Menu with JSON items."""

    items = serializers.SerializerMethodField()

    class Meta:
        model = Menu
        fields = ["id", "name", "display_name", "description", "items", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_items(self, obj):
        """Process menu items."""
        raw_items = obj.items or []
        return self._process_items(raw_items)

    def _process_items(self, items):
        """Recursively process menu items, dropping entries that are not menu-item objects.

        ``Menu.items`` is free JSON (raw admin editor, System Intelligence, imports); one malformed entry must not take the
        whole site's navigation down with a 500.
        """
        processed = []
        if not isinstance(items, list):
            return processed
        for item in items:
            if not isinstance(item, dict):
                continue
            item_type = _menu_text(item.get("type"), "app")
            processed.append(
                {
                    "type": item_type,
                    "title": _menu_text(item.get("title"), ""),
                    "icon": _menu_text(item.get("icon"), ""),
                    "open_in_new_tab": bool(item.get("open_in_new_tab", False)),
                    # Home type always links to "/"
                    "url": "/" if item_type == "home" else _menu_text(item.get("url"), "#"),
                    "children": self._process_items(item.get("children")),
                }
            )
        return processed


def _menu_text(value, default):
    """Menu text fields are strings for the SPA; numbers keep their text, anything else falls back."""
    if isinstance(value, str):
        return value
    if isinstance(value, int | float) and not isinstance(value, bool):
        return str(value)
    return default


class FooterContentSerializer(serializers.ModelSerializer):
    """Serializer for FooterContent structured JSON."""

    class Meta:
        model = FooterContent
        fields = [
            "id",
            "name",
            "slug",
            "content",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "slug", "created_at", "updated_at"]


class HeaderLinkSerializer(serializers.ModelSerializer):
    """One university link in the header's blue bar and the phone menu."""

    class Meta:
        model = HeaderLink
        fields = ["id", "label", "url", "open_in_new_tab", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]
