"""Inlines and list filters of the Sponsors admin."""

from django.contrib import admin
from django.forms.models import BaseInlineFormSet
from unfold.admin import TabularInline

from apps.cms.models import SponsorAlias, SponsorYear
from apps.cms.models.content.sponsors.names import normalize_organization_name
from apps.core.admin import AppAccessInlineMixin


class SponsorYearInline(AppAccessInlineMixin, TabularInline):
    model = SponsorYear
    fields = ("year", "source", "is_hidden")
    readonly_fields = ("source",)
    extra = 0
    verbose_name_plural = "Years on the sponsor wall"


class SponsorAliasFormSet(BaseInlineFormSet):
    """Two rows of one save that are the same spelling: the database only allows one, so say so on the form."""

    def clean(self):
        super().clean()
        seen = set()
        for form in self.forms:
            if not getattr(form, "cleaned_data", None) or form.cleaned_data.get("DELETE"):
                continue
            key = normalize_organization_name(form.cleaned_data.get("spelling", ""))
            if key and key in seen:
                form.add_error("spelling", "Another row already has this spelling (case and punctuation ignored).")
            seen.add(key)


class SponsorAliasInline(AppAccessInlineMixin, TabularInline):
    model = SponsorAlias
    formset = SponsorAliasFormSet
    fields = ("spelling",)
    extra = 0
    verbose_name_plural = "Spellings in the project sheets (a scan matches these, ignoring case and punctuation)"


class HasLogoFilter(admin.SimpleListFilter):
    title = "logo"
    parameter_name = "has_logo"

    def lookups(self, request, model_admin):
        return (("yes", "Has a logo"), ("no", "Missing a logo"))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(logo__isnull=False)
        if self.value() == "no":
            return queryset.filter(logo__isnull=True)
        return queryset


class SponsorYearFilter(admin.SimpleListFilter):
    title = "year"
    parameter_name = "year"

    def lookups(self, request, model_admin):
        years = SponsorYear.objects.order_by("-year").values_list("year", flat=True).distinct()
        return [(str(year), str(year)) for year in years]

    def queryset(self, request, queryset):
        if self.value() and self.value().isdigit():
            return queryset.filter(years__year=int(self.value())).distinct()
        return queryset
