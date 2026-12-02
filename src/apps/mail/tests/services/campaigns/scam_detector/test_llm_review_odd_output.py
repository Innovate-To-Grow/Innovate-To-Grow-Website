"""The AI review never raises, whatever shape the model's JSON has."""

from unittest.mock import patch

from django.test import SimpleTestCase

from apps.mail.services.scam_detector import llm_classifier
from apps.mail.services.scam_detector.llm_classifier import llm_review


def _review(text):
    with (
        patch.object(llm_classifier, "route_problem", return_value=None),
        patch.object(llm_classifier, "resolve_route"),
        patch.object(llm_classifier.SystemIntelligenceConfig, "load"),
        patch.object(llm_classifier.AWSCredentialConfig, "load"),
        patch.object(llm_classifier, "_call_bedrock", return_value=text),
    ):
        return llm_review({"text": "hello"})


class OddOutputTests(SimpleTestCase):
    def test_infinite_risk_score_is_normalized(self):
        result = _review('{"verdict":"legitimate","confidence":0.9,"risk_score":1e400,"reasons":[]}')
        self.assertEqual(result["risk_score"], 0)

    def test_non_list_reasons(self):
        for raw in ("3", "true", "{}"):
            result = _review('{"verdict":"scam","risk_score":5,"reasons":' + raw + "}")
            self.assertEqual(result["reasons"], [])

    def test_string_reasons_are_one_reason(self):
        result = _review('{"verdict":"scam","risk_score":5,"reasons":"Fake invoice"}')
        self.assertEqual(result["reasons"], ["Fake invoice"])

    def test_unexpected_failure_returns_none(self):
        with patch.object(llm_classifier, "_normalize", side_effect=RuntimeError("x")):
            self.assertIsNone(_review('{"verdict":"scam"}'))
