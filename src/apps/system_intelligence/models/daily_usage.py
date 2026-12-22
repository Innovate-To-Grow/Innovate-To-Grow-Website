"""Daily, content-free AI counters, independent of conversation logging and retention."""

import logging

from django.db import models
from django.db.models import F
from django.utils import timezone

from apps.core.models import ProjectControlModel

logger = logging.getLogger(__name__)


class DailyAIUsage(ProjectControlModel):
    class Feature(models.TextChoices):
        CHAT = "public_chat", "Public Chat"
        SEARCH = "ai_search", "AI Search"
        MAIL = "mail_review", "Inbox Scam Review"
        TEST = "provider_test", "Connection Tests"

    day = models.DateField()
    feature = models.CharField(max_length=20, choices=Feature.choices)
    # Snapshot the selected provider and model so changing or deleting a provider preserves prior days.
    provider_name = models.CharField(max_length=128)
    model_id = models.CharField(max_length=256)
    input_tokens = models.PositiveBigIntegerField(default=0)
    output_tokens = models.PositiveBigIntegerField(default=0)
    invocations = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("day", "feature", "provider_name", "model_id"), name="unique_daily_ai_usage"
            )
        ]

    def __str__(self):
        return f"{self.day} · {self.get_feature_display()} · {self.provider_name} · {self.model_id}"

    @classmethod
    def record(cls, *, feature, provider, model_id, usage):
        """Count one completed call atomically. A counter failure must never cause an inference retry."""
        from apps.system_intelligence.services.public_assistant.budget.usage import sanitized_usage

        try:
            tokens = sanitized_usage(usage)
            increments = {
                "input_tokens": tokens.get("inputTokens", 0),
                "output_tokens": tokens.get("outputTokens", 0),
                "invocations": 1,
            }
            cls.objects.update_or_create(
                day=timezone.localdate(timezone=timezone.get_default_timezone()),
                feature=feature,
                provider_name=provider.name,
                model_id=model_id,
                create_defaults=increments,
                defaults={key: F(key) + value for key, value in increments.items()},
            )
            return True
        except Exception:
            logger.exception("Could not record site AI usage for %s", feature)
            return False
