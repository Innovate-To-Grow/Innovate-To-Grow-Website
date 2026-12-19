"""The 30-day Bedrock usage includes models that CloudWatch's ListMetrics no longer lists.

ListMetrics only returns metrics that reported data in the past two weeks. A model used only 15-30 days ago was left
out of the 30-day totals, charts and By Model table; GetMetricData still returns its data when asked for it by id.
"""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.test import TestCase

from apps.system_intelligence.models import AssistantConversationLog, AssistantMessageLog
from apps.system_intelligence.services.usage_stats import fetch_bedrock_metrics

CLOUDWATCH_PATH = "apps.system_intelligence.services.usage_stats.cloudwatch"
NOW = datetime(2026, 11, 30, 13, 0, tzinfo=UTC)
OLD_MODEL = "us.anthropic.claude-sonnet-4-20250514-v1:0"
NEW_MODEL = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"
# Datapoints per model: (days before NOW, input tokens, output tokens, invocations).
DATAPOINTS = {OLD_MODEL: (20, 1000.0, 100.0, 10.0), NEW_MODEL: (2, 50.0, 5.0, 1.0)}


def _fake_cloudwatch():
    """ListMetrics lists only the recent model; GetMetricData answers for whichever model it is asked about."""
    client = MagicMock()
    paginator = MagicMock()
    paginator.paginate.return_value = [{"Metrics": [{"Dimensions": [{"Name": "ModelId", "Value": NEW_MODEL}]}]}]
    client.get_paginator.return_value = paginator

    def get_metric_data(MetricDataQueries, **_kwargs):
        results = []
        for query in MetricDataQueries:
            model_id = query["MetricStat"]["Metric"]["Dimensions"][0]["Value"]
            if model_id not in DATAPOINTS:
                results.append({"Id": query["Id"], "Timestamps": [], "Values": []})
                continue
            days_ago, *values = DATAPOINTS[model_id]
            value = values[["input_tokens", "output_tokens", "invocations"].index(query["Id"].split("_", 1)[1])]
            results.append({"Id": query["Id"], "Timestamps": [NOW - timedelta(days=days_ago)], "Values": [value]})
        return {"MetricDataResults": results}

    client.get_metric_data.side_effect = get_metric_data
    return client


class UnlistedModelUsageTests(TestCase):
    def setUp(self):
        cache.clear()
        search = AssistantConversationLog.objects.create(
            source=AssistantConversationLog.SOURCE_AI_SEARCH, last_activity_at=NOW - timedelta(days=20)
        )
        for model_id in (OLD_MODEL, "deepseek/deepseek-chat"):  # the second one is served by an API-key provider
            turn = AssistantMessageLog.objects.create(
                conversation=search, prompt="find", status=AssistantMessageLog.STATUS_OK, model_id=model_id
            )
            AssistantMessageLog.objects.filter(pk=turn.pk).update(created_at=NOW - timedelta(days=20))
        public = AssistantConversationLog.objects.create(
            source=AssistantConversationLog.SOURCE_PUBLIC_CHAT, last_activity_at=NOW
        )
        AssistantMessageLog.objects.create(
            conversation=public, prompt="hi", status=AssistantMessageLog.STATUS_OK, model_id=NEW_MODEL
        )

    def fetch(self):
        with (
            patch(f"{CLOUDWATCH_PATH}.get_cloudwatch_client", return_value=_fake_cloudwatch()),
            patch(f"{CLOUDWATCH_PATH}.timezone.now", return_value=NOW),
        ):
            return fetch_bedrock_metrics(days=30)

    def test_a_model_used_only_weeks_ago_is_counted(self):
        result = self.fetch()

        self.assertTrue(result["available"])
        self.assertEqual(result["totals"], {"input_tokens": 1050, "output_tokens": 105, "invocations": 11})
        self.assertEqual([row["model_id"] for row in result["by_model"]], [OLD_MODEL, NEW_MODEL])
        self.assertEqual(len(result["daily"]), 2)

    def test_a_model_without_cloudwatch_data_gets_no_row(self):
        model_ids = [row["model_id"] for row in self.fetch()["by_model"]]

        self.assertNotIn("deepseek/deepseek-chat", model_ids)
