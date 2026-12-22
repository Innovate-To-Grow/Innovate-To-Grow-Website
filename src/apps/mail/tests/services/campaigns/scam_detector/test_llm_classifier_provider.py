"""The scam AI second opinion on System Intelligence's one AI model: an API-key provider and Amazon Bedrock both go
through the tool-free agent (with one temperature retry); a disabled or keyless provider skips the review."""

from unittest.mock import MagicMock, patch

from django.test import TestCase

from apps.core.models import AWSCredentialConfig
from apps.mail.services.scam_detector.llm_classifier import llm_review
from apps.system_intelligence.models import DailyAIUsage, SystemIntelligenceConfig
from apps.system_intelligence.tests.services.agents.provider_runtime.helpers import ProviderStoreMixin, make_provider
from apps.system_intelligence.tests.services.providers import make_bedrock_provider

_MODULE = "apps.mail.services.scam_detector.llm_classifier"
_AGENT_PATH = f"{_MODULE}.run_tool_free_agent"
_VERDICT = '{"verdict": "scam", "confidence": 0.8, "risk_score": 90, "reasons": ["lookalike domain"]}'


def _msg():
    return {"uid": "1", "from_email": "a@example.com", "subject": "Verify now", "text": "click", "html": ""}


class LlmReviewProviderTests(ProviderStoreMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.provider = make_provider()
        # No AWSCredentialConfig: the provider route must not need one.
        self.config = SystemIntelligenceConfig.objects.create(
            name="SI", is_active=True, provider=self.provider, model_id="deepseek-chat"
        )

    def test_provider_path_calls_tool_free_agent_with_provider(self):
        with patch(_AGENT_PATH, return_value=MagicMock(text=_VERDICT)) as agent:
            review = llm_review(_msg())
        self.assertEqual(review["verdict"], "scam")
        self.assertEqual(review["reasons"], ["lookalike domain"])
        kwargs = agent.call_args.kwargs
        self.assertEqual(kwargs["provider"], self.provider)
        self.assertEqual(kwargs["model_id"], "deepseek-chat")
        self.assertEqual(kwargs["temperature"], 0.0)
        self.assertEqual(kwargs["max_tokens"], 512)
        self.assertEqual(kwargs["agent_name"], "mail_scam_review")
        self.assertIn("Subject: Verify now", kwargs["input_data"])
        self.assertNotIn("include_temperature", kwargs)

    def test_temperature_rejection_is_retried_once_without_temperature(self):
        effects = [
            Exception("Invalid temperature: only 1 is allowed for this model"),
            MagicMock(text=_VERDICT, usage={"inputTokens": 53}),
        ]
        with patch(_AGENT_PATH, side_effect=effects) as agent:
            review = llm_review(_msg())
        self.assertEqual(review["verdict"], "scam")
        self.assertEqual(agent.call_count, 2)
        usage = DailyAIUsage.objects.get(feature=DailyAIUsage.Feature.MAIL)
        self.assertEqual((usage.provider_name, usage.input_tokens, usage.invocations), (self.provider.name, 53, 1))
        self.assertFalse(agent.call_args_list[1].kwargs["include_temperature"])
        self.assertEqual(agent.call_args_list[1].kwargs["provider"], self.provider)

    def test_other_provider_errors_fall_back_to_rules(self):
        with patch(_AGENT_PATH, side_effect=RuntimeError("boom")) as agent:
            with self.assertLogs(_MODULE, level="WARNING"):
                self.assertIsNone(llm_review(_msg()))
        agent.assert_called_once()

    def test_disabled_provider_skips_the_review(self):
        self.provider.is_enabled = False
        self.provider.save()
        with patch(_AGENT_PATH) as agent:
            self.assertIsNone(llm_review(_msg()))
        agent.assert_not_called()

    def test_keyless_provider_skips_the_review(self):
        keyless = make_provider(name="Kimi", preset="moonshot", with_key=False, enabled=False)
        keyless.is_enabled = True
        keyless.save()
        self.config.provider = keyless
        self.config.save()
        with patch(_AGENT_PATH) as agent:
            self.assertIsNone(llm_review(_msg()))
        agent.assert_not_called()


class LlmReviewBedrockRouteTests(TestCase):
    def test_bedrock_requires_explicit_selection_even_with_aws(self):
        AWSCredentialConfig.objects.create(
            name="AWS",
            is_active=True,
            access_key_id="test",
            secret_access_key="test",
            default_region="us-west-2",
        )
        config = SystemIntelligenceConfig.objects.create(name="SI", is_active=True, model_id="us.anthropic.claude-x")
        with patch(_AGENT_PATH) as agent:
            self.assertIsNone(llm_review(_msg()))
        agent.assert_not_called()
        config.provider = make_bedrock_provider()
        config.save()
        with patch(_AGENT_PATH, return_value=MagicMock(text=_VERDICT)) as agent:
            review = llm_review(_msg())
        self.assertEqual(review["verdict"], "scam")
        kwargs = agent.call_args.kwargs
        self.assertEqual(kwargs["provider"], config.provider)
        self.assertEqual(kwargs["model_id"], "us.anthropic.claude-x")
        self.assertEqual(kwargs["temperature"], 0.0)

    def test_an_unconfigured_config_is_never_called(self):
        with patch(_AGENT_PATH) as agent:
            self.assertIsNone(llm_review(_msg()))
        agent.assert_not_called()
