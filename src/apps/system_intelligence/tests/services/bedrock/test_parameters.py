from django.test import SimpleTestCase

from apps.system_intelligence.services.bedrock.clients.parameters import supports_temperature


class SamplingParametersTests(SimpleTestCase):
    def test_fixed_sampling_models_reject_temperature_for_all_id_forms(self):
        models = [
            "us.anthropic.claude-fable-5",
            "global.anthropic.claude-fable-5-1",
            "anthropic.claude-mythos-preview",
            "anthropic.claude-mythos-5",
            "anthropic.claude-opus-4-7",
            "anthropic.claude-opus-4-8",
            "anthropic.claude-opus-5",
            "anthropic.claude-sonnet-5",
            "arn:aws:bedrock:us-west-2:123456789012:inference-profile/us.anthropic.claude-fable-5",
        ]
        for model in models:
            with self.subTest(model=model):
                self.assertFalse(supports_temperature(model))

    def test_other_models_keep_configured_temperature(self):
        for model in [
            "us.anthropic.claude-sonnet-4-20250514-v1:0",
            "anthropic.claude-opus-4-6",
            "amazon.nova-pro-v1:0",
        ]:
            with self.subTest(model=model):
                self.assertTrue(supports_temperature(model))
