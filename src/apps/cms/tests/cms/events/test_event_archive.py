import json

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.cms.admin.layout.route_options import build_route_editor_context
from apps.cms.models import EventArchive, EventArchiveClass
from apps.event.tests.helpers import make_admin


class ArchiveTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.archive = EventArchive.objects.create(year=2031, season=1, title="Spring fair", is_active=True)
        self.url = "/cms/event-archives/2031-spring/"

    def section(self, **overrides):
        fields = {
            "archive": self.archive,
            "code": "LAB",
            "label": "Labs",
            "start_time": "12:30",
            "slot_minutes": 25,
            "order_count": 3,
            "track_labels": "  One \n\nTwo ",
        }
        return EventArchiveClass(**{**fields, **overrides})

    def test_public_read_and_revalidation_follow_class_edits(self):
        section = self.section(display_order=10)
        section.save()
        self.section(code="NEW", display_order=5).save()
        self.client.credentials(HTTP_AUTHORIZATION="Bearer stale")
        with self.assertNumQueries(2):
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["title"], self.archive.title)
        self.assertEqual([entry["code"] for entry in response.data["classes"]], ["NEW", "LAB"])
        self.assertEqual(
            response.data["classes"][1],
            {
                "code": "LAB",
                "label": "Labs",
                "start_time": "12:30",
                "slot_minutes": 25,
                "order_count": 3,
                "track_labels": ["One", "Two"],
            },
        )
        self.assertEqual(self.client.get(self.url, HTTP_IF_NONE_MATCH=response["ETag"]).status_code, 304)
        section.label = "Updated"
        section.save()
        updated = self.client.get(self.url, HTTP_IF_NONE_MATCH=response["ETag"])
        self.assertEqual(updated.data["classes"][1]["label"], "Updated")

    def test_only_active_terms_are_offered_in_pickers_and_public(self):
        def routes():
            return {entry["url"] for entry in json.loads(build_route_editor_context()["app_routes_json"])}

        self.assertIn(self.archive.route, routes())
        self.assertContains(self.client.get("/sitemap.xml"), self.archive.route)
        self.assertEqual(self.client.get(self.url).data["classes"], [])
        self.archive.is_active = False
        self.archive.save()
        self.assertNotIn(self.archive.route, routes())
        self.assertNotContains(self.client.get("/sitemap.xml"), self.archive.route)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_missing_and_malformed_slugs(self):
        for slug in ("2030-fall", "2031-summer", "constructor", "0000-spring", "99999-fall"):
            self.assertEqual(self.client.get(f"/cms/event-archives/{slug}/").status_code, 404)

    def test_class_form_constraints(self):
        self.section().full_clean()
        for invalid in ({"start_time": "24:00"}, {"slot_minutes": 0}, {"track_labels": "  "}, {"order_count": 0}):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                self.section(**invalid).full_clean()

    def test_admin_renders_class_editor(self):
        self.section().save()
        self.client.force_login(make_admin(email="archive-admin@example.org"))
        response = self.client.get(reverse("admin:cms_eventarchive_change", args=[self.archive.pk]))
        self.assertContains(response, 'name="classes-0-track_labels"')
        self.assertContains(response, 'name="schedule_heading"')
