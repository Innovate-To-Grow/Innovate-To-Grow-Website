from unittest.mock import patch

from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.core.cache import cache
from django.db import transaction
from django.test import override_settings
from django.test.utils import isolate_apps

from apps.cms.models import CMSPage, SiteSettings
from apps.mcp_server.services.operations.inventory import registry
from apps.mcp_server.services.tools.admin.bridge.exposure import exposed_admins
from apps.projects.models import Semester

from ..workflows import DESCRIBE, LIST, WorkflowTests


class RegisteredModelTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.opt_in()

    @override_settings(FRONTEND_URL="https://site.example.invalid")
    def test_root_cms_handoff_is_hidden_when_a_different_homepage_is_published(self):
        root = CMSPage.objects.create(title="Home", slug="root", route="/", status="published")
        target = {"model": "cms.CMSPage", "pk": str(root.pk)}

        def steps():
            return [item["page"] for item in self.ok(LIST, target)["continuations"]]

        self.assertIn("view_on_site", steps())
        settings = SiteSettings.load()
        settings.homepage_page = CMSPage.objects.create(
            title="Welcome", slug="welcome", route="/welcome", status="published"
        )
        settings.save()
        self.assertNotIn("view_on_site", steps())

    def test_every_registered_model_catalog_and_effective_action_names(self):
        paths = self.ok(LIST)
        request = registry.sample_request()
        request.user = self.admin
        for model, ma in admin.site._registry.items():
            label = model._meta.label
            with self.subTest(label=label), transaction.atomic():
                cache.clear()
                self.assertIn(label, paths["models"])
                summary = self.ok(LIST, {"model": label})
                self.assertIn("view", summary["record_tools"])
                actual = self.ok("list_admin_actions", {"model": label})["actions"]
                self.assertEqual({item["name"] for item in actual}, set(ma.get_actions(request)))
                for item in actual:
                    self.assertTrue(item["tool"])
                    self.assertNotIn("No registered adapter", item.get("note", ""))
                transaction.set_rollback(True)

    def test_describe_and_list_every_generic_admin_as_active_staff(self):
        for model, ma in exposed_admins():
            params = {"model": model._meta.label}
            with self.subTest(**params), transaction.atomic():
                cache.clear()
                description = self.ok("describe_model", params)
                rows = self.ok("search_records", params)
                self.assertEqual(description["model"], model._meta.label)
                self.assertEqual(rows["count"], ma.get_queryset(registry.sample_request()).count())
                self.assertIn("can_write", description["permissions"])
                transaction.set_rollback(True)

    def test_named_and_dedicated_action_schemas_and_handoffs(self):
        self.assertIn("properties", self.ok(DESCRIBE, {"operation": "sync_member_sheet"})["parameters"])
        for model, action, path in [
            ("authn.Member", "sync_all_members_to_sheet", "sync_member_sheet"),
            ("event.Event", "sync_registrations_to_sheet", "sync_registration_sheet"),
            ("authn.ContactEmail", "mark_verified", "execute_admin_operation"),
            ("mcp_server.McpConnection", "revoke_selected", "execute_admin_operation"),
        ]:
            item = self.ok("describe_admin_action", {"model": model, "action": action})
            self.assertEqual(item["tool"], path)
            if path != "I2G Admin":
                self.assertIn("properties", item["parameters"])
            else:
                self.assertFalse(item["available"])
        self.connection.allow_delivery = False
        self.connection.save()
        self.assertFalse(
            self.ok(
                "describe_admin_action", {"model": "mail.SmsCampaign", "action": "resume_paused_recipients_action"}
            )["available"]
        )

    @isolate_apps()
    def test_new_registered_model_works_without_any_tool_registration(self):
        class Term(Semester):
            class Meta:
                app_label = "projects"
                proxy = True

        class TermAdmin(admin.ModelAdmin):
            fields = ("year", "season")
            search_fields = ("year",)

            def has_change_permission(self, request, obj=None):
                return obj is None or obj.year is None or obj.year < 2030

        admin.site.register(Term, TermAdmin)
        self.addCleanup(admin.site.unregister, Term)
        ma = admin.site._registry[Term]
        data = {"model": "projects.Term"}
        entries = list(registry.entries_for(Term, ma, registry.sample_request()))
        self.assertIn("update_record", [r.path for r in entries])
        self.assertIn("year", {f["name"] for f in self.ok("describe_model", data)["fields"]})
        row = self.ok("create_record", {**data, "values": {"year": 2028, "season": 1}})
        self.assertEqual(self.ok("search_records", {**data, "query": "2028"})["count"], 1)
        data["pk"] = row["pk"]
        self.ok("update_record", {**data, "values": {"year": 2030}})
        self.assertFalse(self.ok("describe_model", data)["permissions"]["change"])
        self.assertIn("does not allow", self.fails("update_record", {**data, "values": {"year": 2031}}))
        self.ok("get_record", data)
        self.approved("delete_record", data)
        self.assertFalse(Term.objects.exists())
        self.assertEqual(LogEntry.objects.filter(user=self.admin, object_id=data["pk"]).count(), 3)

    def test_adapter_invocation_reports_changed_model_access(self):
        from apps.authn.models import ContactEmail

        ma = admin.site._registry[ContactEmail]
        with patch.object(ma, "has_change_permission", return_value=False):
            self.assertFalse(
                self.ok("describe_admin_action", {"model": "authn.ContactEmail", "action": "make_primary"})["available"]
            )
