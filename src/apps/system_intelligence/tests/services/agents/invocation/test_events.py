from types import SimpleNamespace

from django.test import SimpleTestCase

from apps.system_intelligence.services.agents.invocation.errors import is_temperature_deprecated_error
from apps.system_intelligence.services.agents.invocation.events import usage_event
from apps.system_intelligence.services.agents.invocation.runner import usage_payload


class UsageEventTests(SimpleTestCase):
    def test_usage_event_maps_agents_usage_to_existing_shape(self):
        usage = SimpleNamespace(input_tokens=10, output_tokens=4, total_tokens=14)

        self.assertEqual(
            usage_event(usage),
            {"type": "usage", "inputTokens": 10, "outputTokens": 4, "totalTokens": 14},
        )

    def test_missing_or_empty_usage_is_none(self):
        self.assertIsNone(usage_event(None))
        self.assertIsNone(usage_event({}))

    def test_dict_and_model_dump_usage_and_cached_tokens(self):
        class Dumped:
            input_tokens_details = [{"cached_tokens": 3}]

            def model_dump(self):
                return {"inputTokens": 5, "outputTokens": 2, "total_tokens": None}

        self.assertEqual(
            usage_event(Dumped()),
            {"type": "usage", "inputTokens": 5, "outputTokens": 2, "totalTokens": 7, "cacheReadInputTokens": 3},
        )
        details = SimpleNamespace(input_tokens_details=SimpleNamespace(cached_tokens=4))
        self.assertEqual(usage_event(details)["cacheReadInputTokens"], 4)
        self.assertIsNone(usage_event(SimpleNamespace(input_tokens_details=[])))

    def test_usage_payload_is_zero_filled(self):
        self.assertEqual(usage_payload(None), {"inputTokens": 0, "outputTokens": 0, "totalTokens": 0})
        self.assertEqual(
            usage_payload({"input_tokens": 3, "output_tokens": 1}),
            {"inputTokens": 3, "outputTokens": 1, "totalTokens": 4},
        )


class TemperatureDeprecatedErrorTests(SimpleTestCase):
    def test_rejections_of_temperature_are_recognised_in_the_cause_chain(self):
        try:
            try:
                raise ValueError("temperature is deprecated for this model")
            except ValueError as inner:
                raise RuntimeError("wrapper") from inner
        except RuntimeError as outer:
            self.assertTrue(is_temperature_deprecated_error(outer))
        self.assertTrue(is_temperature_deprecated_error(ValueError("Only the default sampling is allowed")))

    def test_other_errors_are_not(self):
        self.assertFalse(is_temperature_deprecated_error(ValueError("network down")))
        self.assertFalse(is_temperature_deprecated_error(ValueError("temperature too high, retry later")))
