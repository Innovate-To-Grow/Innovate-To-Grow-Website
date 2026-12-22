"""The live preview on the sheet-sync page: the preview card for the settings as they stand in the form, unsaved.
It only reads the spreadsheet; it never saves settings, queues work, posts messages or writes to a sheet."""

import copy

from django.core.exceptions import PermissionDenied
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.urls import path

from apps.event.models import Event, RegistrationSheetSyncConfig
from apps.event.services import registration_sheet_sync as sync_api

from .form import RegistrationSheetSyncForm

PREVIEW_TEMPLATE = "admin/event/event/_sheet_sync_preview.html"
QUOTA_RETRY_SECONDS = 30  # How long the page waits after Google refuses a read for quota.


def _refused_for_quota(exc):
    """Whether Google refused a read because the per-minute quota is spent (HTTP 429)."""
    return getattr(exc.__cause__, "code", None) == 429


class SheetSyncLivePreviewMixin:
    """The live preview of ``RegistrationSheetSyncAdminMixin``."""

    def get_urls(self):
        return [
            path(
                "<uuid:pk>/sheet-sync/preview/",
                self.admin_site.admin_view(self.registration_sheet_live_preview_view),
                name="event_event_sheet_sync_preview",
            ),
        ] + super().get_urls()

    def registration_sheet_live_preview_view(self, request, pk):
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        event = get_object_or_404(Event, pk=pk)
        if not self.has_change_permission(request, event):
            raise PermissionDenied("You do not have permission to preview registration sheet settings.")
        config = RegistrationSheetSyncConfig.objects.filter(event=event).first() or RegistrationSheetSyncConfig(
            event=event
        )
        form = RegistrationSheetSyncForm(request.POST, event=event, config=config)
        context = {"event": event, "can_change": True, "live": True, "form": form, "preview": None}
        status = 200
        if not form.is_valid():
            context["live_error"], status = "Correct these settings to update the preview:", 400
        elif not form.cleaned_data["spreadsheet"]:
            context["live_hint"] = "Enter a spreadsheet URL or ID to see where registrations would go."
        else:
            draft_event, draft_config = copy.copy(event), copy.copy(config)
            form.apply(draft_event, draft_config)
            try:
                context["preview"] = sync_api.inspect_registration_sheet(
                    draft_event, config=draft_config, include_tabs=request.POST.get("live_tabs") != "0"
                )
            except sync_api.RegistrationSyncError as exc:
                context["live_error"], status = str(exc), 400
                if _refused_for_quota(exc):
                    context["live_error"], status = "Google is limiting reads for a moment.", 429
        response = TemplateResponse(request, PREVIEW_TEMPLATE, context, status=status)
        if status == 429:
            response["Retry-After"] = str(QUOTA_RETRY_SECONDS)
        return response
