import uuid

from django.test import TestCase

from apps.core.models import ProjectControlModel
from apps.system_intelligence.models import LLMProviderConfig, SystemIntelligenceConfig


class SystemIntelligenceProjectControlModelTests(TestCase):
    def test_system_intelligence_models_use_project_control_fields(self):
        config = SystemIntelligenceConfig.objects.create(name="System Intelligence", is_active=True)
        provider = LLMProviderConfig.objects.create(name="DeepSeek")

        for model in (SystemIntelligenceConfig, LLMProviderConfig):
            self.assertTrue(issubclass(model, ProjectControlModel))

        for obj in (config, provider):
            self.assertIsInstance(obj.id, uuid.UUID)
            self.assertIsNotNone(obj.created_at)
            self.assertIsNotNone(obj.updated_at)

    def test_system_intelligence_config_load_keeps_unsaved_default_without_pk(self):
        config = SystemIntelligenceConfig.load()

        self.assertIsNone(config.pk)
        self.assertTrue(config._state.adding)
        self.assertFalse(config.is_configured)
        self.assertEqual(config.model_id, "")

    def test_system_intelligence_config_load_ignores_inactive_row(self):
        SystemIntelligenceConfig.objects.create(name="Stale", is_active=False)

        config = SystemIntelligenceConfig.load()

        self.assertIsNone(config.pk)
        self.assertTrue(config._state.adding)
        self.assertFalse(config.is_configured)
