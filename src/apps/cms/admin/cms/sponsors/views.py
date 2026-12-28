"""The Sponsors admin's scan button and merge action."""

from django.contrib import messages
from django.contrib.admin import helpers
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse

from apps.cms.services.pages.sponsors.merge import merge_sponsors
from apps.cms.services.pages.sponsors.scan import scan_project_sponsors
from apps.cms.services.pages.sponsors.wall_locks import SponsorWallConflict

CHANGELIST = "admin:cms_sponsor_changelist"


def scan_view(model_admin, request):
    if not model_admin.has_add_permission(request):
        raise PermissionDenied("You do not have permission to add sponsors.")
    # Only the page's POST form (CSRF-checked by admin_view) scans: a GET, such as a link followed from another
    # site with the admin's session cookie, must not add sponsors.
    if request.method == "POST":
        result = scan_project_sponsors()
        messages.success(
            request,
            f"Scanned {result.organizations} organization(s) in current and past projects: "
            f"{result.sponsors_created} new sponsor(s), {result.years_added} new sponsor year(s).",
        )
    return redirect(reverse(CHANGELIST))


def merge_action(model_admin, request, queryset):
    sponsors = list(queryset.select_related("logo").prefetch_related("years", "aliases"))
    if len(sponsors) < 2:
        messages.warning(request, "Select at least two sponsors to merge.")
        return None
    if request.POST.get("confirm_merge"):
        target = next((sponsor for sponsor in sponsors if str(sponsor.pk) == request.POST.get("target")), None)
        if target is None:
            messages.error(request, "Choose the sponsor to keep.")
        else:
            try:
                merged = merge_sponsors(target, sponsors)
            except SponsorWallConflict as exc:
                messages.warning(request, f"{exc.messages[0]} Nothing was merged. Review the sponsors and try again.")
                return None
            messages.success(request, f'Merged {merged} sponsor(s) into "{target}".')
            return None
    context = {
        **model_admin.admin_site.each_context(request),
        "title": "Merge sponsors",
        "opts": model_admin.opts,
        "sponsors": sponsors,
        "action_checkbox_name": helpers.ACTION_CHECKBOX_NAME,
    }
    return TemplateResponse(request, "admin/sponsors/merge.html", context)
