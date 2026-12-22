"""Token usage reported by one agent run, as a plain dict."""

from typing import Any


def usage_event(usage: Any) -> dict[str, Any] | None:
    if usage is None:
        return None
    input_tokens = metadata_int(usage, "input_tokens", "inputTokens")
    output_tokens = metadata_int(usage, "output_tokens", "outputTokens")
    total_tokens = metadata_int(usage, "total_tokens", "totalTokens") or input_tokens + output_tokens
    cache_read_tokens = nested_metadata_int(usage, "input_tokens_details", "cached_tokens")
    if not any((input_tokens, output_tokens, total_tokens, cache_read_tokens)):
        return None
    event = {
        "type": "usage",
        "inputTokens": input_tokens,
        "outputTokens": output_tokens,
        "totalTokens": total_tokens,
    }
    if cache_read_tokens:
        event["cacheReadInputTokens"] = cache_read_tokens
    return event


def metadata_int(obj: Any, *keys: str) -> int:
    data = obj.model_dump() if hasattr(obj, "model_dump") else obj if isinstance(obj, dict) else {}
    for key in keys:
        value = data.get(key)
        if value is None:
            value = getattr(obj, key, None)
        if isinstance(value, int):
            return value
    return 0


def nested_metadata_int(obj: Any, attr: str, key: str) -> int:
    nested = getattr(obj, attr, None)
    if isinstance(nested, list):
        nested = nested[0] if nested else None
    if isinstance(nested, dict):
        value = nested.get(key)
    else:
        value = getattr(nested, key, None)
    return value if isinstance(value, int) else 0
