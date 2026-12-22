from django.core.cache import cache
from django.test import SimpleTestCase

from apps.system_intelligence.models import LLMProviderConfig
from apps.system_intelligence.services.agents.providers.capabilities import (
    supports_temperature,
)

Preset = LLMProviderConfig.Preset


class SupportsTemperatureTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.provider = LLMProviderConfig(preset=Preset.ANTHROPIC)

    def test_bedrock_delegates_to_bedrock_rules(self):
        bedrock = LLMProviderConfig(preset=Preset.BEDROCK)
        self.assertFalse(supports_temperature("us.anthropic.claude-opus-4-7-v1:0", bedrock))
        self.assertTrue(supports_temperature("us.anthropic.claude-sonnet-4-20250514-v1:0", bedrock))
        # Bedrock rules need the "anthropic." vendor prefix; a bare name is not a Bedrock id.
        self.assertTrue(supports_temperature("claude-opus-4-7", bedrock))
        self.assertTrue(supports_temperature(None, bedrock))

    def test_fixed_sampling_claude_families(self):
        for model in (
            "claude-opus-4-7",
            "claude-opus-4-8-20260101",
            "claude-opus-5",
            "claude-sonnet-5",
            "claude-fable-5",
            "claude-mythos-5",
            "claude-mythos-preview",
            "anthropic/claude-opus-4-7",
            "anthropic.claude-sonnet-5",
            "us.anthropic.claude-opus-4-7-v1:0",
            "vertex:claude-opus-5",
            "claude-fable-5@20260101",
            "claude-sonnet-5.1",
            "  CLAUDE-OPUS-5  ",
        ):
            with self.subTest(model=model):
                self.assertFalse(supports_temperature(model, self.provider))

    def test_fixed_sampling_openai_and_kimi_models(self):
        for model in (
            "o1",
            "o1-mini",
            "o3-mini",
            "o4-mini",
            "openai/o3",
            "gpt-5",
            "gpt-5-mini",
            "openai/gpt-5-nano",
            "kimi-k2-thinking",
            "kimi-k2-thinking-turbo",
            "moonshot/kimi-k2-thinking",
        ):
            with self.subTest(model=model):
                self.assertFalse(supports_temperature(model, self.provider))

    def test_models_that_accept_temperature(self):
        for model in (
            "",
            None,
            "claude-sonnet-4-5",
            "claude-opus-4-1",
            "claude-opus-4-6",
            "claude-opus-50",
            "claude-haiku-4-5",
            "gpt-4o",
            "gpt-4.1-mini",
            "o10",
            "foo-o1",
            "deepseek-chat",
            "kimi-k2-0905-preview",
        ):
            with self.subTest(model=model):
                self.assertTrue(supports_temperature(model, self.provider))
