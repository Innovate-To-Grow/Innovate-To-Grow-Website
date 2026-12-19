"""Shared set-up for the Winners display page tests: a signed-in admin, a schedule with winners and the page's form."""

from django.contrib import admin
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.event.models import CurrentProjectSchedule
from apps.event.tests.helpers import make_superuser
from apps.event.tests.helpers.schedules import make_winners_schedule

PAGE = "admin:event_currentprojectschedule_winners_display"
PREVIEW = "admin:event_currentprojectschedule_winners_display_preview"


def schedule_admin():
    return admin.site._registry[CurrentProjectSchedule]


def block_data(index, html="<p>Thank you!</p>", position="end_of_section", enabled=True, block_id=""):
    """One custom HTML block as the page's form sends it: ``custom_html-<index>-…`` (no ``enabled`` when unticked)."""
    data = {f"custom_html-{index}-id": block_id, f"custom_html-{index}-position": position}
    data[f"custom_html-{index}-html"] = html
    if enabled:
        data[f"custom_html-{index}-enabled"] = "on"
    return data


class WinnersDisplayCase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_superuser(email="winners-admin@example.com")
        self.client.force_login(self.user)
        self.schedule = make_winners_schedule(show_winners=False)
        self.page_url = reverse(PAGE, args=[self.schedule.pk])
        self.preview_url = reverse(PREVIEW, args=[self.schedule.pk])

    def form_data(self, **overrides):
        """The page's form as a browser sends it with the defaults; ``None`` leaves a checkbox unticked."""
        data = {
            "show_winners": None,
            "heading": "",
            "show_event_name": "on",
            "grand_show": "on",
            "grand_style": "line",
            "tracks_show": "on",
            "award_label_CAP": "",
            "award_label_CSE": "",
            "size_heading": "default",
            "size_grand_label": "default",
            "size_grand_winner": "default",
            "size_track": "default",
        }
        data.update(overrides)
        return {name: value for name, value in data.items() if value is not None}

    def reload(self):
        return CurrentProjectSchedule.objects.get(pk=self.schedule.pk)
