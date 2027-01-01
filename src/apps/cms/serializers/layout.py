import re

from rest_framework import serializers

from apps.cms.app_routes import APP_PAGE_ROUTES
from apps.cms.models.content.layout.app_page_content import APP_PAGE_SECTIONS

from ..models import (
    AppPageContent,
    FooterContent,
    HeaderLink,
    Menu,
    SiteSettings,
)


class PublicSiteSerializer(serializers.ModelSerializer):
    """Only public identity fields. Never expose the rest of the settings row through /layout/."""

    organization_logo_url = serializers.CharField(source="organization_logo.image_url", default="")
    site_logo_url = serializers.CharField(source="site_logo.image_url", default="")
    compact_logo_url = serializers.CharField(source="compact_logo.image_url", default="")
    site_icon_url = serializers.CharField(source="site_icon.image_url", default="")
    app_pages = serializers.SerializerMethodField()
    event_archive_index = serializers.SerializerMethodField()
    privacy_route = serializers.SerializerMethodField()

    def get_privacy_route(self, site):
        page = site.privacy_page
        return page.route if page and page.status == "published" else "/privacy"

    def get_app_pages(self, site):
        defaults = {r["url"]: r["title"] for r in APP_PAGE_ROUTES}
        pages = {page.route: page for page in AppPageContent.objects.filter(route__in=list(defaults))}
        site_name = site.site_name or SiteSettings._meta.get_field("site_name").default
        archive = pages.get("/past-projects")
        names = {
            "site_name": site_name,
            "site_short_name": site.site_short_name or site_name,
            "organization_name": site.organization_name.strip()
            or SiteSettings._meta.get_field("organization_name").get_default(),
            "past_projects_title": archive.title if archive else defaults["/past-projects"],
        }

        def render(text):
            return re.sub(r"{([a-z_]+)}", lambda match: names.get(match[1], match[0]), text)

        return {
            route: {
                "title": page.title,
                "intro": render(page.intro),
                "meta_description": render(page.meta_description),
                **{key: render(getattr(page, key)) for key in APP_PAGE_SECTIONS[route][1]},
            }
            for route, page in pages.items()
        }

    def get_event_archive_index(self, site):
        page = site.event_archive_index
        if page and page.status == "published":
            return {"route": page.route, "title": page.title}
        return None

    class Meta:
        model = SiteSettings
        fields = (
            "site_name",
            "site_short_name",
            "meta_description",
            "organization_name",
            "organization_url",
            "privacy_route",
            "organization_privacy_url",
            "organization_logo_url",
            "site_logo_url",
            "compact_logo_url",
            "site_icon_url",
            "show_header_date",
            "app_pages",
            "event_archive_index",
        )
        read_only_fields = fields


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
