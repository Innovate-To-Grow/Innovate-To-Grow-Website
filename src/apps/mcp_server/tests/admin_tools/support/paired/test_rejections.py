"""Compare browser refusals and MCP errors, including dynamically restricted Admin objects and fields."""

from unittest.mock import patch

from django.apps import apps
from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.core.cache import cache
from django.test import override_settings

from apps.event.tests.helpers import make_event, make_member, make_registration, make_ticket
from apps.mcp_server.models import McpCallLog

from ..workflows import WorkflowTests
from .browser import outcome, submit, url
from .cases import form_cases


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class PairedRejections(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def test_all_add_permissions(self):
        for label, (values, _) in form_cases().items():
            model = apps.get_model(label)
            with (
                self.subTest(model=label),
                patch.object(admin.site._registry[model], "has_add_permission", return_value=False),
            ):
                cache.clear()
                count = model._base_manager.count()
                page = self.client.post(url(model, "add"), {"_save": "Save"})
                self.assertEqual(page.status_code, 403)
                self.assertIn(
                    "does not allow you to", self.fails("create_record", {"model": label, "values": values}).lower()
                )
                self.assertEqual(model._base_manager.count(), count)

    def test_form_validation(self):
        bad_fields = {
            "cms.CMSEmbedAllowedHost": ("hostname", "https://example.org/"),
            "cms.RouteRedirect": ("destination_path", "/unpublished-page"),
            "cms.HeaderLink": ("label", ""),
            "cms.Menu": ("name", ""),
            "cms.NewsArticle": ("published_at", "2026-18-44T10:00"),
            "cms.NewsFeedSource": ("feed_url", "example"),
            "event.Event": ("end_date", "2028-01-01"),
            "event.EventRegistration": ("ticket", "1000000000"),
            "mail.EmailCampaign": ("subject", ""),
            "mail.SmsCampaign": ("message", ""),
            "projects.Project": ("project_title", ""),
            "projects.Semester": ("season", 90),
        }
        cases = form_cases()
        for label, (key, value) in bad_fields.items():
            with self.subTest(model=label):
                cache.clear()
                values = {**cases[label][0], key: value}
                model = apps.get_model(label)
                count = model._base_manager.count()
                page = submit(self.client, model, None, values)
                self.assertEqual(page.status_code, 200)
                errors = page.context_data["adminform"].form.errors
                self.assertTrue(errors)
                refused = self.fails("create_record", {"model": label, "values": values})
                if key == "published_at":
                    self.assertIn(key, errors)
                    self.assertIn("ISO 8601 datetime", refused)
                else:
                    for messages in errors.values():
                        for message in messages:
                            self.assertIn(message, refused)
                self.assertEqual(model._base_manager.count(), count)
        self.assertFalse(LogEntry.objects.filter(user=self.admin).exists())
        self.assertEqual(McpCallLog.objects.filter(actor=self.admin, status="error").count(), len(bad_fields))

    def test_object_and_read_only_field(self):
        event = make_event()
        reg = make_registration(make_member(), event, make_ticket(event))
        model = type(reg)
        data = {"model": model._meta.label, "pk": str(reg.pk)}
        previous = outcome(reg)
        for verb in ("change", "delete"):
            with (
                self.subTest(verb=verb),
                patch.object(
                    admin.site._registry[model],
                    "has_" + verb + "_permission",
                    side_effect=lambda request, obj=None: obj != reg,
                ),
            ):
                response = self.client.post(url(model, verb, reg.pk), {"post": "yes", "_save": "Save"})
                self.assertEqual(response.status_code, 403)
                error = (
                    self.fails("delete_record", data)
                    if verb == "delete"
                    else self.fails("update_record", {**data, "values": {"ticket": str(reg.ticket_id)}})
                )
                self.assertIn("does not allow you to", error.lower())
        forged = {"attendee_organization": "Unauthorized"}
        response = submit(self.client, model, reg.pk, {}, **forged)
        self.assertEqual(response.status_code, 302)
        self.assertIn("read-only", self.fails("update_record", {**data, "values": forged}))
        reg.refresh_from_db()
        self.assertDictEqual(outcome(reg), previous)
