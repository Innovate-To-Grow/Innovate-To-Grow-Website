from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from django.db import DatabaseError
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.system_intelligence.models import (
    AssistantConversationLog,
    AssistantMessageLog,
    DailyAIUsage,
    LLMProviderConfig,
)
from apps.system_intelligence.services.usage_stats.site import compute_site_usage


@override_settings(TIME_ZONE="America/Los_Angeles")
class SiteUsageTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate(timezone=timezone.get_default_timezone())
        self.conversation = AssistantConversationLog.objects.create(
            source=AssistantConversationLog.SOURCE_PUBLIC_CHAT, last_activity_at=timezone.now()
        )

    def log(self, model, tokens, **kwargs):
        return AssistantMessageLog.objects.create(
            conversation=self.conversation,
            prompt="private prompt",
            reply="private answer",
            model_id=model,
            token_usage=tokens,
            status=kwargs.pop("status", "ok"),
            **kwargs,
        )

    def record(self, provider, usage):
        return DailyAIUsage.record(
            feature=DailyAIUsage.Feature.MAIL,
            provider=LLMProviderConfig(name=provider),
            model_id="shared-model",
            usage=usage,
        )

    def test_mixed_providers_and_legacy_logs_match_in_all_breakdowns(self):
        self.record("Primary", {"inputTokens": 5, "outputTokens": 2})
        self.record("Primary", {"inputTokens": 10, "outputTokens": 3})
        self.record("Other", {"inputTokens": 4, "outputTokens": 1})
        self.log("openai/team/model", {"inputTokens": 2, "outputTokens": 1})
        self.log("global.openai.test", {"inputTokens": 1, "outputTokens": 4})
        self.log("global.openai.test", {"inputTokens": 99}, usage_counted=True)
        self.log("model", {"totalTokens": 10}, status="budget")
        self.log("model", {"inputTokens": 0, "outputTokens": 0})
        self.log("model", {"inputTokens": -1, "outputTokens": "bad"})
        with self.assertNumQueries(2):
            usage = compute_site_usage(self.today)
        self.assertNotIn("private", str(usage))
        self.assertEqual(usage["totals"], {"input_tokens": 22, "output_tokens": 11, "invocations": 5})
        for key in ("daily", "by_feature", "by_model"):
            for metric, expected in usage["totals"].items():
                self.assertEqual(sum(row[metric] for row in usage[key]), expected)
        self.assertEqual(len(usage["daily"]), 30)
        self.assertEqual(usage["daily"][-1]["date"], self.today.isoformat())
        self.assertEqual(usage["daily"][-1]["invocations"], 5)
        models = {(row["provider"], row["model_id"]): row["invocations"] for row in usage["by_model"]}
        self.assertEqual(
            models,
            {
                ("Amazon Bedrock", "global.openai.test"): 1,
                ("OpenAI", "team/model"): 1,
                ("Primary", "shared-model"): 2,
                ("Other", "shared-model"): 1,
            },
        )

    def test_window_uses_site_midnight_even_with_an_active_visitor_timezone(self):
        start = datetime(2026, 3, 1, 8, tzinfo=UTC)
        today = start.date() + timedelta(days=29)
        for stamp in [start - timedelta(seconds=1), start, datetime(2026, 3, 31, 7, tzinfo=UTC)]:
            row = self.log("model", {"totalTokens": 10})
            AssistantMessageLog.objects.filter(pk=row.pk).update(created_at=stamp)
        with timezone.override("Asia/Tokyo"):
            data = compute_site_usage(today)
        self.assertEqual(data["totals"]["invocations"], 1)
        self.assertEqual(data["daily"][0]["invocations"], 1)

    def test_missing_usage_still_counts_completed_calls(self):
        self.record("Gateway", None)
        self.record("Gateway", {"inputTokens": True, "outputTokens": 10**15})
        self.assertEqual(
            compute_site_usage(self.today)["totals"], {"input_tokens": 0, "output_tokens": 0, "invocations": 2}
        )

    def test_record_failure_is_nonfatal(self):
        with (
            patch.object(DailyAIUsage.objects, "update_or_create", side_effect=DatabaseError),
            self.assertLogs("apps.system_intelligence.models.daily_usage", level="ERROR"),
        ):
            self.assertFalse(self.record("Gateway", {}))
