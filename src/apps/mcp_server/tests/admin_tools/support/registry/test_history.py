import json
from unittest.mock import patch
from urllib.parse import urlsplit

from django.contrib import admin
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType

from apps.cms.models import CMSPage
from apps.core.models import SMTPProviderConfig
from apps.dynamic_forms.tests.admin.support.factories import admin_user, grant, respond
from apps.dynamic_forms.tests.helpers import make_published_form
from apps.mcp_server.services.operations.inventory.registry import inventory
from apps.projects.models import Semester

from .. import make_semester
from ..paired.browser import url
from ..workflows import WorkflowTests


def target(obj):
    return {"model": obj._meta.label, "pk": str(obj.pk)}


class HistoryTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)
        self.grant("read")

    def entry(self, obj, text):
        return LogEntry.objects.create(
            user=self.admin,
            content_type=ContentType.objects.get_for_model(obj, for_concrete_model=False),
            object_id=str(obj.pk),
            object_repr="private-note",
            action_flag=CHANGE,
            change_message=text,
        )

    def test_history_routes_mirror_admin_and_expose_only_visible_fields(self):
        paths = {r.model for r in inventory() if r.kind == "history" and r.path == "get_record_history"}
        private = {"system_intelligence.AssistantConversationLog", "system_intelligence.AssistantMessageLog"}
        self.assertEqual(paths, {model._meta.label for model in admin.site._registry} - private)
        for label in private:
            target_log = {"model": label.lower(), "pk": "1"}
            self.assertIn("I2G Admin", self.fails("get_record_history", target_log))
            self.assertIn("I2G Admin", self.fails("list_admin_capabilities", target_log))
            listing = self.ok("list_admin_capabilities", {"model": label})
            self.assertEqual(listing["operations"], [])
            self.assertEqual(listing["record_tools"]["history"]["tool"], "I2G Admin")
        row = make_semester()
        self.entry(make_semester(2026), "wrong-object")
        label = Semester._meta.get_field("year").verbose_name
        self.entry(
            row,
            json.dumps(
                [
                    {"changed": {"fields": [str(label).title(), "private-note"]}},
                    {"changed": {"object": "sensitive", "fields": ["Season"]}},
                ]
            ),
        )
        self.entry(row, "private-note")
        data = self.ok("get_record_history", target(row))
        self.assertIsNone(data["next_offset"])
        self.assertEqual(data["entries"][0]["actor_id"], str(self.admin.pk))
        self.assertEqual(data["entries"][0]["changed_fields"], ["year"])
        self.assertNotIn("private-note", str(data))
        self.assertEqual(urlsplit(data["admin_url"]).path, url(Semester, "history", row.pk))
        response = self.client.get(urlsplit(data["admin_url"]).path)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([e["id"] for e in data["entries"]], [str(e.pk) for e in response.context_data["action_list"]])
        info = self.ok("list_admin_capabilities", target(row))
        self.assertTrue(info["record_tools"]["history"]["available"])

    def test_restricted_response_history_checks_view_grant_and_queryset(self):
        form, version = make_published_form(owner=admin_user())
        row = respond(form, version)
        self.entry(row, "private-note")
        self.fails("get_record_history", target(row))
        grant(form, self.admin, "view_responses")
        self.assertEqual(len(self.ok("get_record_history", target(row))["entries"]), 1)
        with patch.object(admin.site._registry[LogEntry], "has_view_permission", return_value=False):
            self.fails("get_record_history", target(row))

    def test_private_and_dedicated_models_paginate_without_private_values(self):
        settings = SMTPProviderConfig.objects.create(name="Test", host="localhost", is_active=False)
        self.entry(settings, '[{"changed":{"fields":["Password","private-note","Username"]}}]')
        data = self.ok("get_record_history", target(settings))
        self.assertEqual(data["entries"][0]["changed_fields"], [])
        page = CMSPage.objects.create(title="Page", slug="page", route="/page")
        for _ in range(100):
            self.entry(page, "[]")
        final = self.entry(page, "{}")
        data = self.ok("get_record_history", target(page))
        self.assertEqual(data["next_offset"], 100)
        last = self.ok("get_record_history", {**target(page), "offset": 100})
        self.assertEqual(last["entries"][0]["id"], str(final.pk))

    def test_custom_history_requires_an_explicit_adapter(self):
        obj = make_semester()
        with patch.object(admin.site._registry[Semester], "history_view"):
            self.assertIn("no standard history", self.fails("get_record_history", target(obj)))
            routes = {r.name: r.path for r in inventory() if r.kind == "page"}
            self.assertEqual(routes["projects_semester_history"], "")
