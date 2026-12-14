from django.contrib import admin
from django.db.models import Prefetch
from django.urls import path, reverse
from django.utils.html import format_html, format_html_join

from apps.cms.models import Sponsor, SponsorAlias, SponsorYear
from apps.cms.models.content.sponsors.names import normalize_organization_name
from apps.core.admin import BaseModelAdmin

from .parts import HasLogoFilter, SponsorAliasInline, SponsorYearFilter, SponsorYearInline
from .views import merge_action, scan_view


@admin.register(Sponsor)
class SponsorAdmin(BaseModelAdmin):
    """The sponsor wall: one row per organization, with its logo, spellings and years."""

    # Staff fix many logos and names in a row; each save is a small, reversible edit.
    require_confirmation = False
    change_list_template = "admin/sponsors/change_list.html"
    list_display = ("name", "logo_preview", "years_display", "website", "is_hidden")
    list_filter = (HasLogoFilter, SponsorYearFilter, "is_hidden")
    search_fields = ("name", "aliases__spelling")
    autocomplete_fields = ("logo",)
    readonly_fields = ("logo_preview",)
    fieldsets = (
        (
            "Sponsor",
            {
                "fields": ("name", "logo", "logo_preview", "website", "is_hidden"),
                "description": (
                    "Pick the logo from CMS Assets (type to search; the + button uploads a new image). "
                    "Two sponsors that are the same organization: select both in the list and use "
                    "“Merge selected sponsors”."
                ),
            },
        ),
    )
    inlines = (SponsorYearInline, SponsorAliasInline)
    actions = ("merge_selected",)

    def get_queryset(self, request):
        years = Prefetch("years", queryset=SponsorYear.objects.order_by("-year"))
        return super().get_queryset(request).select_related("logo").prefetch_related(years)

    def has_delete_permission(self, request, obj=None):
        # A deleted sponsor that a project still names comes back, logo-less, at the next scan: hide it instead.
        # Merging still removes the merged sponsors.
        return False

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        sponsor = form.instance
        key = normalize_organization_name(sponsor.name)
        # A sponsor added by hand is found by later scans under its own name, unless that spelling is taken.
        if key and not sponsor.aliases.exists() and not SponsorAlias.objects.filter(normalized_name=key).exists():
            SponsorAlias.objects.create(sponsor=sponsor, spelling=sponsor.name[:255])

    def get_urls(self):
        scan = path("scan/", self.admin_site.admin_view(self.scan), name="cms_sponsor_scan")
        return [scan, *super().get_urls()]

    def scan(self, request):
        return scan_view(self, request)

    def changelist_view(self, request, extra_context=None):
        extra_context = {**(extra_context or {}), "scan_url": reverse("admin:cms_sponsor_scan")}
        return super().changelist_view(request, extra_context=extra_context)

    @admin.action(description="Merge selected sponsors", permissions=["change"])
    def merge_selected(self, request, queryset):
        return merge_action(self, request, queryset)

    @admin.display(description="Logo")
    def logo_preview(self, obj):
        if not obj.logo or not obj.logo.file:
            return "-"
        return format_html(
            '<img src="{}" alt="{}" style="max-height: 48px; max-width: 120px; object-fit: contain;" />',
            obj.logo.public_url,
            obj.name,
        )

    @admin.display(description="Years")
    def years_display(self, obj):
        # Struck through: hidden in that year only.
        parts = [format_html("<s>{}</s>", row.year) if row.is_hidden else str(row.year) for row in obj.years.all()]
        if not parts:
            return "-"
        return format_html_join(", ", "{}", ((part,) for part in parts))
