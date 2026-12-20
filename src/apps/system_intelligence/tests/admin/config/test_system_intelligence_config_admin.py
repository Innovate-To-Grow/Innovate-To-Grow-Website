from unittest.mock import patch

from django.contrib.admin.sites import AdminSite
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from apps.event.tests.helpers import make_superuser
from apps.system_intelligence.admin.config.config_admin import SystemIntelligenceConfigAdmin
from apps.system_intelligence.models import (
    LLMProviderConfig,
    SystemIntelligenceConfig,
)
from apps.system_intelligence.tests.admin.base import rendered_badge
from apps.system_intelligence.tests.admin.config.test_model_admin import BEDROCK, GROUPED, USAGE_FIELD, USAGE_LABEL


class SystemIntelligenceConfigAdminTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.admin_user = make_superuser()
        self.admin = SystemIntelligenceConfigAdmin(SystemIntelligenceConfig, AdminSite())

    def _request(self):
        request = self.factory.get("/admin/")
        request.user = self.admin_user
        request.session = "session"
        request._messages = FallbackStorage(request)
        return request

    def test_status_badge_active_and_inactive(self):
        active = SystemIntelligenceConfig(name="A", is_active=True)
        inactive = SystemIntelligenceConfig(name="B", is_active=False)
        self.assertEqual(rendered_badge(self.admin.status_badge, active), ("Active", "success"))
        self.assertEqual(rendered_badge(self.admin.status_badge, inactive), ("Inactive", "danger"))

    def test_model_display_empty(self):
        obj = SystemIntelligenceConfig(name="A", model_id="")
        self.assertEqual(self.admin.model_display(obj), "—")

    def test_no_provider_does_not_fetch_aws_catalog(self):
        with patch(BEDROCK) as catalog:
            self.assertEqual(self.admin.model_display(SystemIntelligenceConfig()), "No AI provider selected")
        catalog.assert_not_called()

    def test_model_display_resolves_friendly_name(self):
        obj = SystemIntelligenceConfig(
            name="A", provider=LLMProviderConfig(preset="bedrock", is_enabled=True), model_id="claude-2"
        )
        with patch(BEDROCK, return_value=GROUPED):
            self.assertEqual(self.admin.model_display(obj), "Claude Two")

    def test_model_display_falls_back_to_id_when_not_found(self):
        obj = SystemIntelligenceConfig(
            name="A", provider=LLMProviderConfig(preset="bedrock", is_enabled=True), model_id="unknown-id"
        )
        with patch(BEDROCK, return_value=GROUPED):
            self.assertEqual(self.admin.model_display(obj), "unknown-id")

    def test_model_display_falls_back_to_id_on_exception(self):
        obj = SystemIntelligenceConfig(
            name="A", provider=LLMProviderConfig(preset="bedrock", is_enabled=True), model_id="some-id"
        )
        with patch(BEDROCK, side_effect=RuntimeError("boom")):
            self.assertEqual(self.admin.model_display(obj), "some-id")

    def test_model_display_names_the_provider_without_reading_bedrock(self):
        provider = LLMProviderConfig.objects.create(
            name="DeepSeek", preset=LLMProviderConfig.Preset.DEEPSEEK, is_enabled=True
        )
        obj = SystemIntelligenceConfig(name="A", provider=provider, model_id="deepseek-chat")
        with patch(BEDROCK) as catalog:
            self.assertEqual(self.admin.model_display(obj), "DeepSeek · deepseek-chat")
        catalog.assert_not_called()

    def test_has_delete_permission_blocks_active_config(self):
        active = SystemIntelligenceConfig.objects.create(name="Active", is_active=True)
        request = self._request()
        self.assertFalse(self.admin.has_delete_permission(request, active))

    def test_has_delete_permission_allows_inactive_config(self):
        inactive = SystemIntelligenceConfig.objects.create(name="Inactive", is_active=False)
        request = self._request()
        self.assertTrue(self.admin.has_delete_permission(request, inactive))

    def test_get_actions_drops_delete_selected(self):
        request = self._request()
        actions = self.admin.get_actions(request)
        self.assertNotIn("delete_selected", actions)

    def test_global_token_limit_sits_with_the_other_assistant_limits(self):
        fieldsets = dict(self.admin.fieldsets)
        public_fields = list(fieldsets["Public Limits"]["fields"])

        self.assertIn("public_assistant_global_token_limit", public_fields)
        self.assertEqual(
            public_fields.index("public_assistant_global_token_limit"),
            public_fields.index("public_assistant_ip_token_window_seconds") + 1,
        )

    def test_change_form_is_split_into_tabs_that_keep_every_field_once(self):
        names = [str(name) for name, _options in self.admin.fieldsets if name]
        self.assertEqual(names, ["AI Model", "Public Assistant", "Public Limits", "Audit Logging", "Info"])
        self.assertTrue(all(options.get("classes") == ["tab"] for name, options in self.admin.fieldsets if name))
        fields = [field for _name, options in self.admin.fieldsets for field in options["fields"]]
        self.assertEqual(len(fields), len(set(fields)))
        for field in ("provider", "model_id", "public_assistant_system_prompt", "public_assistant_log_enabled"):
            self.assertIn(field, fields)

    # Save directly: the confirm-on-save step is covered by apps.core's own tests.
    @override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
    def test_change_form_renders_and_saves_the_global_token_limit(self):
        config = SystemIntelligenceConfig.objects.create(name="Editable", is_active=False)
        url = reverse("admin:system_intelligence_systemintelligenceconfig_change", args=[config.pk])
        self.client.force_login(self.admin_user)

        with patch(BEDROCK, return_value=GROUPED):
            page = self.client.get(url)
            self.assertEqual(page.status_code, 200)
            self.assertContains(page, 'name="public_assistant_global_token_limit"')
            self.assertContains(page, "Global Token Limit (per feature, per 24 hours)")
            # The read-only usage display is on the form, and is not an input.
            self.assertContains(page, USAGE_LABEL)
            self.assertNotContains(page, f'name="{USAGE_FIELD}"')
            self.assertContains(page, "Per-Visitor / Per-Member Token Limit")
            self.assertNotContains(page, "Per-IP")

            data = dict(page.context["adminform"].form.initial)
            data.update(
                {
                    "public_assistant_global_token_limit": "750000",
                    "public_assistant_starter_questions": "[]",
                    "model_id": "claude-1",
                }
            )
            saved = self.client.post(url, {key: value for key, value in data.items() if value is not None})

        self.assertEqual(saved.status_code, 302, getattr(saved, "context", None) and saved.context["errors"])
        config.refresh_from_db()
        self.assertEqual(config.public_assistant_global_token_limit, 750_000)
