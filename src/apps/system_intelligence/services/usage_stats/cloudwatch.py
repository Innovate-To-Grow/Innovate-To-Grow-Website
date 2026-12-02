"""Read Bedrock usage metrics from CloudWatch (free GetMetricData reads only).

AWS publishes per-model invocation and token counters to the ``AWS/Bedrock``
CloudWatch namespace at no charge. We read those here instead of Cost Explorer
(``ce``), which bills per request and is deliberately never called anywhere in
this codebase.

The service degrades gracefully: a missing/denied IAM permission or absent AWS
credentials returns ``{"available": False, ...}`` with empty series rather than
raising into the dashboard view.
"""

from datetime import timedelta

from botocore.exceptions import BotoCoreError, ClientError
from django.utils import timezone

from apps.system_intelligence.models import AssistantMessageLog, ChatMessage
from apps.system_intelligence.services.bedrock.clients import get_cloudwatch_client
from apps.system_intelligence.services.bedrock.clients.exceptions import BedrockError

from .cloudwatch_queries import _METRICS, _discover_model_ids, _get_metric_data


def _empty(reason):
    return {
        "available": False,
        "reason": reason,
        "by_model": [],
        "daily": [],
        "today": {"input_tokens": 0, "output_tokens": 0, "invocations": 0},
        "totals": {"input_tokens": 0, "output_tokens": 0, "invocations": 0},
    }


def fetch_bedrock_metrics(*, days=30):
    """Return Bedrock usage metrics for the trailing ``days`` window.

    Shape::

        {
            "available": True,
            "by_model": [{"model_id", "input_tokens", "output_tokens", "invocations"}],
            "daily": [{"date", "input_tokens", "output_tokens", "invocations"}],
            "today": {"input_tokens", "output_tokens", "invocations"},
            "totals": {"input_tokens", "output_tokens", "invocations"},
        }
    """
    try:
        client = get_cloudwatch_client()
    except BedrockError:
        # No active/configured AWS credentials.
        return _empty("unconfigured")
    except Exception:  # noqa: BLE001 -- e.g. a DB error loading credentials; never 500 the dashboard.
        return _empty("error")

    try:
        now = timezone.now()
        start = now - timedelta(days=days)
        listed = _discover_model_ids(client)
        unlisted = [model_id for model_id in _locally_used_model_ids(start) if model_id not in listed]
        results = _get_metric_data(client, listed + unlisted, start, now)
    except (ClientError, BotoCoreError):
        # AccessDenied, throttling, network -- never surface to the view.
        return _empty("permission")
    except Exception:  # noqa: BLE001 -- defensive: a dashboard must never 500 on metrics.
        return _empty("error")

    return _build_payload(results, now, unlisted=set(unlisted))


def _locally_used_model_ids(since) -> list[str]:
    """The model ids this app recorded calls with since *since* (staff chat replies and public-assistant turns).

    ListMetrics only lists metrics that reported data in the past two weeks, so a model used only earlier in a
    30-day window would be left out; GetMetricData still returns its older datapoints when asked for it by id.
    """
    model_ids = set(
        ChatMessage.objects.filter(role="assistant", created_at__gte=since)
        .exclude(model_id="")
        .values_list("model_id", flat=True)
    )
    model_ids.update(
        AssistantMessageLog.objects.filter(created_at__gte=since)
        .exclude(model_id="")
        .values_list("model_id", flat=True)
    )
    return sorted(model_ids)


def _zero_counters() -> dict:
    return {"input_tokens": 0, "output_tokens": 0, "invocations": 0}


def _fold_model_series(series, model_index, *, totals, today, daily_map, today_cutoff) -> dict:
    """Add one model's datapoints to the running totals; return that model's own totals."""
    model_totals = _zero_counters()
    for _metric_name, key in _METRICS:
        entry = series.get(f"m{model_index}_{key}") or {"timestamps": [], "values": []}
        for ts, value in zip(entry["timestamps"], entry["values"], strict=False):
            amount = int(round(value))
            model_totals[key] += amount
            totals[key] += amount
            daily_map.setdefault(ts.date().isoformat(), _zero_counters())[key] += amount
            if ts >= today_cutoff:
                today[key] += amount
    return model_totals


def _build_payload(results, now, unlisted=frozenset()):
    """Fold the raw per-query series into by_model / daily / totals / today.

    A model in *unlisted* (asked for because the app used it, not because ListMetrics listed it) gets a by_model row
    only if CloudWatch has data for it: a model served by an API-key provider has none.
    """
    daily_map = {}  # ISO date string -> counters
    totals = _zero_counters()
    today = _zero_counters()
    today_cutoff = now - timedelta(hours=24)
    by_model = [
        {
            "model_id": model_id or "(all models)",
            **_fold_model_series(
                results["series"],
                model_index,
                totals=totals,
                today=today,
                daily_map=daily_map,
                today_cutoff=today_cutoff,
            ),
        }
        for model_index, model_id in enumerate(results["model_ids"])
    ]
    by_model = [row for row in by_model if row["model_id"] not in unlisted or any(row[key] for _m, key in _METRICS)]
    daily = [{"date": date, **counters} for date, counters in sorted(daily_map.items())]
    by_model.sort(key=lambda row: row["input_tokens"] + row["output_tokens"], reverse=True)

    return {
        "available": True,
        "by_model": by_model,
        "daily": daily,
        "today": today,
        "totals": totals,
    }
