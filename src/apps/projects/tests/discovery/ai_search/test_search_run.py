"""run_past_project_ai_search: model-route checks, usage accounting and candidate-bound results (model mocked)."""

from types import SimpleNamespace
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase

from apps.projects.services.ai_search.search import PreparedPastProjectAISearch, run_past_project_ai_search
from apps.system_intelligence.models import SystemIntelligenceConfig
from apps.system_intelligence.services.bedrock import BedrockError
from apps.system_intelligence.tests.services.providers import make_keyed_provider

AGENT = "apps.projects.services.ai_search.search.run_tool_free_agent"
FIRST = "6c1a5f4e-1b7d-4a3e-9a2f-2f0b1d7c9e11"
SECOND = "0d9f3a7c-5e2b-4c8d-8f1a-7b6e5d4c3b22"


def prepared(**overrides):
    values = {
        "limit": 1,
        "system_text": "s" * 40,
        "prompt": "p" * 400,
        "max_tokens": 100,
        "estimated_input_tokens": 110,
        "candidate_ids": frozenset({FIRST, SECOND}),
    }
    values.update(overrides)
    return PreparedPastProjectAISearch(**values)


class RunPastProjectAISearchTests(TestCase):
    def setUp(self):
        cache.clear()
        self.config = SystemIntelligenceConfig.objects.create(
            name="AI", is_active=True, provider=make_keyed_provider(), model_id="deepseek-chat"
        )

    def run_search(self, reply, **overrides):
        with patch(AGENT, return_value=reply) as agent:
            outcome = run_past_project_ai_search(
                query="solar", limit=1, config=self.config, prepared=prepared(**overrides)
            )
        return outcome, agent

    def test_missing_model_is_refused_before_any_model_call(self):
        self.config.model_id = ""
        self.config.save()

        with patch(AGENT) as agent, self.assertRaisesMessage(BedrockError, "No AI model"):
            run_past_project_ai_search(query="solar", limit=1, config=self.config, prepared=prepared())

        agent.assert_not_called()

    def test_reported_usage_is_returned_as_is(self):
        usage = {"inputTokens": 5, "outputTokens": 2, "totalTokens": 7}

        outcome, _agent = self.run_search(SimpleNamespace(text=f'{{"ids": ["{FIRST}"]}}', usage=usage))

        self.assertEqual(outcome["usage"], usage)

    def test_missing_or_zero_usage_falls_back_to_a_character_estimate(self):
        text = f'{{"ids": ["{FIRST}"]}}'
        for usage in (None, {}, {"totalTokens": 0}):
            with self.subTest(usage=usage):
                outcome, _agent = self.run_search(SimpleNamespace(text=text, usage=usage))

                expected_input = (40 + 400) // 4
                expected_output = len(text) // 4
                self.assertEqual(
                    outcome["usage"],
                    {
                        "inputTokens": expected_input,
                        "outputTokens": expected_output,
                        "totalTokens": expected_input + expected_output,
                    },
                )

    def test_results_are_limited_and_bound_to_the_offered_candidates(self):
        outsider = "11111111-2222-4333-8444-555555555555"
        reply = SimpleNamespace(text=f'{{"ids": ["{outsider}", "{SECOND}", "{FIRST}"]}}', usage={"totalTokens": 3})

        outcome, agent = self.run_search(reply)

        self.assertEqual(outcome["project_ids"], [SECOND])
        self.assertEqual(agent.call_args.kwargs["max_tokens"], 100)
        self.assertEqual(agent.call_args.kwargs["input_data"], "p" * 400)

    def test_provider_failure_that_is_not_about_temperature_is_not_retried(self):
        with patch(AGENT, side_effect=RuntimeError("throttled")) as agent:
            with self.assertRaisesMessage(BedrockError, "Past project AI search error: throttled"):
                run_past_project_ai_search(query="solar", limit=1, config=self.config, prepared=prepared())

        agent.assert_called_once()
