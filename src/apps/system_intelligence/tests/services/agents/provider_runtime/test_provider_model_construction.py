"""Model construction, call arguments, and sampling settings for AI providers."""

from importlib.util import find_spec
from unittest import skipUnless
from unittest.mock import patch

from django.test import TestCase

from apps.core.models import AWSCredentialConfig
from apps.system_intelligence.services.agents.definition.agent_builder import build_model_settings
from apps.system_intelligence.services.agents.definition.litellm import build_litellm_model, litellm_call_args
from apps.system_intelligence.services.agents.invocation.errors import SystemIntelligenceAgentError
from apps.system_intelligence.services.agents.invocation.runner import run_tool_free_agent
from apps.system_intelligence.services.agents.providers import ProviderConfigurationError
from apps.system_intelligence.tests.services.providers import make_bedrock_provider

from .helpers import ProviderStoreMixin, StopCall, capture_acompletion, make_provider

_AGENTS_INSTALLED = find_spec("agents") is not None


class ProviderModelConstructionTests(ProviderStoreMixin, TestCase):
    def test_disabled_or_keyless_provider_is_refused_with_fixed_text(self):
        disabled = make_provider(enabled=False)
        with self.assertRaisesMessage(ProviderConfigurationError, 'The AI provider "DeepSeek" is disabled.'):
            build_litellm_model(aws_config=AWSCredentialConfig(name="x"), model_id="deepseek-chat", provider=disabled)
        keyless = make_provider(name="Kimi", preset="moonshot", enabled=False, with_key=False)
        keyless.is_enabled = True  # bypasses clean(): the runtime must still refuse it
        with self.assertRaisesMessage(ProviderConfigurationError, "has no API key installed"):
            build_litellm_model(aws_config=AWSCredentialConfig(name="x"), model_id="kimi-latest", provider=keyless)

    def test_custom_provider_without_base_url_is_refused(self):
        provider = make_provider(name="Gateway", preset="custom", base_url="")
        with patch("socket.getaddrinfo") as dns:
            with self.assertRaisesMessage(ProviderConfigurationError, 'The AI provider "Gateway" has no base URL.'):
                build_litellm_model(aws_config=AWSCredentialConfig(name="x"), model_id="m", provider=provider)
        dns.assert_not_called()

    def test_missing_or_disabled_provider_never_resolves_aws_credentials(self):
        aws = AWSCredentialConfig(is_active=True, access_key_id="test", secret_access_key="test")
        for provider in (None, make_bedrock_provider(enabled=False)):
            with self.subTest(provider=provider):
                with self.assertRaises(ProviderConfigurationError):
                    build_litellm_model(aws_config=aws, provider=provider, model_id="us.anthropic.claude-x")
                with self.assertRaises(ProviderConfigurationError):
                    litellm_call_args(aws, provider)

    def test_bedrock_route_still_requires_aws(self):
        with self.assertRaisesMessage(SystemIntelligenceAgentError, "AWS credentials are not configured"):
            build_litellm_model(
                aws_config=AWSCredentialConfig(name="x"),
                model_id="us.anthropic.claude-sonnet-4-5",
                provider=make_bedrock_provider(),
            )

    @skipUnless(_AGENTS_INSTALLED, "openai-agents SDK not installed")
    def test_sync_tool_free_call_threads_the_provider(self):
        provider = make_provider()
        with capture_acompletion() as calls, self.assertRaises(StopCall):
            run_tool_free_agent(
                system_text="s", input_data="hi", aws_config=None, model_id="deepseek-chat", max_tokens=8,
                temperature=None, provider=provider,
            )  # fmt: skip
        self.assertEqual(calls[0]["model"], "openai/deepseek-chat")

    def test_blank_model_is_refused(self):
        provider = make_provider()
        with self.assertRaises(ProviderConfigurationError):
            build_litellm_model(aws_config=AWSCredentialConfig(name="x"), model_id="  ", provider=provider)

    def test_call_args_are_timeout_for_provider_and_aws_keys_for_bedrock(self):
        provider = make_provider(request_timeout_seconds=30)
        self.assertEqual(litellm_call_args(None, provider), {"timeout": 30})
        aws = AWSCredentialConfig(
            name="AWS", is_active=True, access_key_id="AKIA", secret_access_key="S", default_region="us-west-2"
        )
        self.assertEqual(
            litellm_call_args(aws, make_bedrock_provider()),
            {"aws_access_key_id": "AKIA", "aws_secret_access_key": "S", "aws_region_name": "us-west-2"},
        )

    @skipUnless(_AGENTS_INSTALLED, "openai-agents SDK not installed")
    def test_model_settings_include_usage_only_for_openai_format(self):
        common = {"max_tokens": 10, "temperature": 0.5, "include_temperature": True, "extra_args": {"timeout": 9}}
        openai = make_provider()
        settings = build_model_settings(**common, model_id="deepseek-chat", provider=openai)
        self.assertTrue(settings.include_usage)
        self.assertEqual(settings.temperature, 0.5)
        self.assertEqual(settings.extra_args, {"timeout": 9})

        anthropic = make_provider(name="DeepSeek A", preset="deepseek_anthropic")
        self.assertIsNone(build_model_settings(**common, model_id="deepseek-chat", provider=anthropic).include_usage)
        bedrock = build_model_settings(
            **common, model_id="us.anthropic.claude-sonnet-4-20250514-v1:0", provider=make_bedrock_provider()
        )
        self.assertIsNone(bedrock.include_usage)

    @skipUnless(_AGENTS_INSTALLED, "openai-agents SDK not installed")
    def test_model_settings_drop_temperature_for_fixed_sampling_provider_model(self):
        provider = make_provider(name="OpenAI", preset="openai")
        settings = build_model_settings(
            max_tokens=10, temperature=0.5, include_temperature=True, model_id="o3-mini", provider=provider
        )
        self.assertIsNone(settings.temperature)
