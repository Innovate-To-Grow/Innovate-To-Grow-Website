"""The schedule's own date, location and description: stored on the row, edited in the admin, sent by the API."""

import datetime

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.event.models import CurrentProjectSchedule
from apps.event.services import sync_schedule
from apps.event.tests.admin.current_projects.test_current_project_admin import _CurrentProjectScheduleAdminCase
from apps.event.tests.helpers import sample_projects_records, sample_tracks_records


def _synced_schedule(**fields):
    config = CurrentProjectSchedule.objects.create(name="Demo Day", **fields)
    sync_schedule(config, tracks_records=sample_tracks_records(), projects_records=sample_projects_records())
    return config


class ScheduleEventMetaApiTest(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def test_payload_event_carries_date_location_and_description(self):
        _synced_schedule(
            date=datetime.date(2026, 5, 1),
            location="  Conference Center, UC Merced  ",
            description=" A day of capstone presentations. ",
        )

        event = self.client.get("/event/schedule/").data["event"]

        self.assertEqual(event["name"], "Demo Day")
        self.assertEqual(event["date"], "2026-05-01")
        self.assertEqual(event["location"], "Conference Center, UC Merced")
        self.assertEqual(event["description"], "A day of capstone presentations.")

    def test_unset_fields_are_sent_as_empty_strings(self):
        _synced_schedule()

        event = self.client.get("/event/schedule/").data["event"]

        self.assertEqual(event["date"], "")
        self.assertEqual(event["location"], "")
        self.assertEqual(event["description"], "")

    def test_editing_a_field_changes_the_payload_and_its_etag(self):
        config = _synced_schedule(location="Room 101")
        first = self.client.get("/event/schedule/")

        config.location = "Room 202"
        config.save()
        second = self.client.get("/event/schedule/", HTTP_IF_NONE_MATCH=first["ETag"])

        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.data["event"]["location"], "Room 202")
        self.assertNotEqual(second["ETag"], first["ETag"])


class ScheduleEventMetaAdminTest(_CurrentProjectScheduleAdminCase):
    def test_change_form_edits_the_event_fields(self):
        config = CurrentProjectSchedule.objects.create(name="Demo Day", is_active=False)
        url = reverse("admin:event_currentprojectschedule_change", args=[config.pk])

        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        for field in ("date", "location", "description"):
            self.assertIn(field, response.context["adminform"].form.fields)
