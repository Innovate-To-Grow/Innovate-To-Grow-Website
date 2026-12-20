"""Turning tool output into an MCP ``CallToolResult`` and arguments into an audit-safe copy."""

import json

from django.core.serializers.json import DjangoJSONEncoder

from apps.core.services.db_tools.safe_orm import SENSITIVE_FIELD_RE

# Claude Code drops an MCP result over 25,000 tokens (and Claude.ai over about 150,000 characters). Dense JSON can
# run near 2.5 characters a token, so 60,000 characters plus the hint below stays under both, and a cut result still
# reaches the model with its "truncated" hint instead of being replaced by the client's own error.
MAX_RESULT_CHARS = 60_000
MAX_LOGGED_ARGUMENT_CHARS = 20_000
MAX_SUMMARY_CHARS = 2_000
# The only text a read's log summary keeps: identifiers and labels, never names, addresses or content.
SUMMARY_TEXT_KEYS = frozenset({"model", "pk", "id", "status", "channel"})
LEFT_OUT = "…"


def to_json(value) -> str:
    return json.dumps(value, cls=DjangoJSONEncoder, ensure_ascii=False, default=str)


def tool_result(data, *, is_error: bool = False) -> dict:
    text = data if isinstance(data, str) else to_json(data)
    if len(text) > MAX_RESULT_CHARS:
        text = text[:MAX_RESULT_CHARS] + "\n… (truncated: narrow the request, e.g. with fields, filters or a limit)"
    result = {"content": [{"type": "text", "text": text}], "isError": is_error}
    if isinstance(data, dict) and not is_error and len(text) <= MAX_RESULT_CHARS:
        result["structuredContent"] = json.loads(to_json(data))
    return result


def summarize(data) -> str:
    text = data if isinstance(data, str) else to_json(data)
    return text[:MAX_SUMMARY_CHARS]


def _shape(key, value):
    if isinstance(value, list):
        return f"{len(value)} item(s)"
    if isinstance(value, dict):
        return "{" + LEFT_OUT + "}"
    if isinstance(value, bool | int | float) or value is None:
        return value
    return str(value)[:100] if key in SUMMARY_TEXT_KEYS else LEFT_OUT


def read_summary(data):
    """What the call log keeps of a read's result: its keys, list lengths, numbers and flags, and the identifiers in
    ``SUMMARY_TEXT_KEYS``. Names, addresses, content and nested values are left out, so the log records what the AI
    looked at (model, pk, how many rows) without keeping a copy of the personal data it read."""
    if isinstance(data, dict):
        return {key: _shape(key, value) for key, value in data.items()}
    return _shape(None, data)


def redact(value):
    """A copy of tool arguments for the audit log, with secret-looking keys masked and the size capped."""
    if isinstance(value, dict):
        return {k: "***" if SENSITIVE_FIELD_RE.search(str(k)) else redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def loggable_arguments(arguments: dict) -> dict:
    clean = redact(dict(arguments or {}))
    text = to_json(clean)
    if len(text) > MAX_LOGGED_ARGUMENT_CHARS:
        return {"_truncated": text[:MAX_LOGGED_ARGUMENT_CHARS]}
    return json.loads(text)
