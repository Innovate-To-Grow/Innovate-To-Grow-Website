"""Pulling the current-project schedule from its Google Sheet: the sync actions, the Pull and auto-sync views."""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseNotAllowed
from django.shortcuts import redirect
from django.urls import path, reverse
from unfold.decorators import action

from apps.core.admin.mixins.post_only import post_only_action

from ...models import CurrentProjectSchedule
from ...services import ScheduleSyncError, sync_schedule


class ScheduleSheetPullMixin:
    """The Google Sheet sync actions and views of ``CurrentProjectScheduleAdmin``."""

    # ``permissions=["change"]`` makes Unfold call ``has_change_permission``
    # before the view runs, so the admin check is enforced like the custom views.
    @action(
        description="Sync from Google Sheets",
        url_path="sync-from-google-sheets",
        icon="sync",
        permissions=["change"],
    )
    @post_only_action(
        title="Sync from Google Sheets",
        message="Pull this schedule from its Google Sheet now? Its tracks and projects are replaced by the sheet's.",
        button="Sync",
    )
    def sync_from_google_sheets(self, request, object_id):
        """Changelist row action: sync this row and return to the list."""
        changelist_url = reverse("admin:event_currentprojectschedule_changelist")
        self._sync_by_object_id(request, object_id)
        return redirect(changelist_url)

    @action(
        description="Sync from Google Sheets",
        url_path="sync-from-google-sheets-detail",
        icon="sync",
        permissions=["change"],
    )
    @post_only_action(
        title="Sync from Google Sheets",
        message="Pull this schedule from its Google Sheet now? Its tracks and projects are replaced by the sheet's.",
        button="Sync",
    )
    def sync_from_google_sheets_detail(self, request, object_id):
        """Change-form action: sync this row and stay on its change form."""
        config = self._sync_by_object_id(request, object_id)
        if config is None:
            return redirect(reverse("admin:event_currentprojectschedule_changelist"))
        return redirect(reverse("admin:event_currentprojectschedule_change", args=[config.pk]))

    def _sync_by_object_id(self, request, object_id):
        config = CurrentProjectSchedule.load_by_id(object_id)
        if config is None:
            messages.error(request, "Schedule not found.")
            return None
        self._run_sync(request, config)
        return config

    def _run_sync(self, request, config):
        try:
            stats = sync_schedule(config, sync_type="manual")
        except ScheduleSyncError as exc:
            messages.error(request, f"Sync failed for '{config}': {exc}")
            return
        messages.success(request, f"Synced '{config}': {stats.summary()}")

    def get_urls(self):
        custom_urls = [
            path(
                "pull/",
                self.admin_site.admin_view(self.pull_view),
                name="event_currentprojectschedule_pull",
            ),
            path(
                "save-sync-settings/",
                self.admin_site.admin_view(self.save_sync_settings_view),
                name="event_currentprojectschedule_save_sync_settings",
            ),
        ]
        return custom_urls + super().get_urls()

    def pull_view(self, request):
        # Custom URL: re-check the ModelAdmin's permission hook before a schedule sync.
        if not self.has_change_permission(request):
            raise PermissionDenied("You do not have permission to sync the schedule.")
        if request.method != "POST":
            # The sync rebuilds the schedule: a GET (link, prefetch, cross-site navigation) must not run it.
            return HttpResponseNotAllowed(["POST"])
        changelist_url = reverse("admin:event_currentprojectschedule_changelist")
        config = self._overview_schedule()
        if not config:
            messages.error(request, "No configuration found. Add one first.")
            return redirect(changelist_url)
        self._run_sync(request, config)
        return redirect(changelist_url)

    def save_sync_settings_view(self, request):
        # Custom URL: re-check the ModelAdmin's permission hook before changing auto-sync.
        if not self.has_change_permission(request):
            raise PermissionDenied("You do not have permission to change sync settings.")
        changelist_url = reverse("admin:event_currentprojectschedule_changelist")
        if request.method != "POST":
            return redirect(changelist_url)
        config = self._overview_schedule()
        if not config:
            messages.error(request, "No active configuration to update.")
            return redirect(changelist_url)
        config.auto_sync_enabled = request.POST.get("auto_sync_enabled") == "1"
        try:
            interval = int(request.POST.get("sync_interval_minutes", 60))
            config.sync_interval_minutes = max(1, min(1440, interval))
        except (ValueError, TypeError):
            pass
        config.save(update_fields=["auto_sync_enabled", "sync_interval_minutes", "updated_at"])
        messages.success(request, "Auto-sync settings saved.")
        return redirect(changelist_url)
