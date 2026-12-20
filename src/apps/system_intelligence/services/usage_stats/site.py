"""Site AI activity by local calendar day, feature, provider and model."""

from collections import Counter, defaultdict
from datetime import datetime, time, timedelta

from django.utils import timezone

from apps.system_intelligence.models import AssistantMessageLog, DailyAIUsage, LLMProviderConfig
from apps.system_intelligence.services.public_assistant.budget.usage import sanitized_usage

DAYS = 30
METRICS = ("input_tokens", "output_tokens", "invocations")


def _legacy_route(model_id):
    # Historical logs saved bare Bedrock IDs and <preset>/<model> for other providers.
    if not model_id:
        return "Unknown", "Unknown"
    prefix, separator, model = model_id.partition("/")
    if separator and prefix in LLMProviderConfig.Preset.values:
        return LLMProviderConfig.Preset(prefix).label, model
    return LLMProviderConfig.Preset.BEDROCK.label, model_id


def _records(first, today):
    yield from DailyAIUsage.objects.filter(day__range=(first, today)).values_list(
        "day", "feature", "provider_name", "model_id", *METRICS
    )

    # Only uncounted audit rows can supplement the counters. A successful empty
    # search may never have reached a model, so require evidence of token use.
    tz = timezone.get_default_timezone()
    messages = (
        AssistantMessageLog.objects.filter(
            usage_counted=False,
            created_at__gte=datetime.combine(first, time.min, tzinfo=tz),
            created_at__lt=datetime.combine(today + timedelta(days=1), time.min, tzinfo=tz),
            status__in=(AssistantMessageLog.STATUS_OK, AssistantMessageLog.STATUS_ERROR),
        )
        .order_by()
        .values_list("created_at", "conversation__source", "model_id", "token_usage")
    )
    for created, feature, model_id, raw in messages.iterator():
        tokens = sanitized_usage(raw)
        if any(tokens.values()):
            yield (
                timezone.localdate(created, tz),
                feature,
                *_legacy_route(model_id),
                tokens.get("inputTokens", 0),
                tokens.get("outputTokens", 0),
                1,
            )


def compute_site_usage(today):
    first = today - timedelta(days=DAYS - 1)
    daily = {first + timedelta(days=i): Counter(dict.fromkeys(METRICS, 0)) for i in range(DAYS)}
    models = defaultdict(Counter)
    features = defaultdict(Counter)
    totals = Counter(dict.fromkeys(METRICS, 0))

    for day, feature, provider, model, inputs, outputs, calls in _records(first, today):
        counts = {"input_tokens": inputs, "output_tokens": outputs, "invocations": calls}
        for group in (totals, daily[day], models[provider, model], features[feature]):
            group.update(counts)

    labels = dict(DailyAIUsage.Feature.choices)
    return {
        "available": True,
        "totals": dict(totals),
        "daily": [{"date": day.isoformat(), **counts} for day, counts in daily.items()],
        "by_model": [
            {"provider": provider, "model_id": model, **counts}
            for (provider, model), counts in sorted(models.items(), key=lambda row: (-row[1]["invocations"], row[0]))
        ],
        "by_feature": [
            {"feature": labels.get(feature, feature), **counts} for feature, counts in sorted(features.items())
        ],
    }
