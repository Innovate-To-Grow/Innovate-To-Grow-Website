"""Turning tool output into an MCP ``CallToolResult`` and arguments into an audit-safe copy."""

import json

from django.core.serializers.json import DjangoJSONEncoder

from apps.core.services.db_tools.safe_orm import SENSITIVE_FIELD_RE

from .base import READ

# Claude Code drops an MCP result over 25,000 tokens (and Claude.ai over about 150,000 characters). Dense JSON can
# run near 2.5 characters a token, so a result of at most 60,000 characters stays under both, and a cut result still
# reaches the model, with its note, instead of being replaced by the client's own error.
MAX_RESULT_CHARS = 60_000
# A longer object result stays valid JSON (``fit``): its long texts are cut to the first of these lengths that makes
# it fit, then its long lists to the first of ``LIST_STEPS`` items. ``truncated_fields`` names each cut value.
TEXT_STEPS = (20_000, 5_000, 1_000, 200)
LIST_STEPS = (50, 20, 5)
MAX_LISTED_CUTS = 50
# Ends every cut text. A write whose arguments hold it is refused (``arguments.check_arguments``).
CUT_MARK = "[cut by MCP"
# What the AI can do about a cut answer of these tools (``cut_hint`` adds what holds for every tool).
CUT_HINTS = {
    "search_records": "Ask for fewer fields, a smaller limit or narrower filters, or read one record with get_record.",
    "find_members": "Narrow the query or lower the limit.",
    "cms_list_pages": "Narrow the query or lower the limit.",
    "get_record": "Read the whole value on the record's page in I2G Admin.",
    "cms_get_page": "For the full array use cms_get_page with blocks_as_json=true, or block_id for one block. "
    "Start at offset=0, follow next_offset until null and join only chunks with the same updated_at and length "
    "before parsing JSON. "
    "Use cms_update_block with data_patch to change just one key.",
    "preview_schedule_sync": "The sync itself uses every row of the sheet; check the sheet for the rest.",
    "preview_past_projects_sync": "The sync itself uses every row of the sheet; check the sheet for the rest.",
}
MAX_LOGGED_ARGUMENT_CHARS = 20_000
MAX_SUMMARY_CHARS = 2_000
# The only text a read's log summary keeps: identifiers and labels, never names, addresses or content.
SUMMARY_TEXT_KEYS = frozenset({"model", "pk", "id", "status", "channel"})
LEFT_OUT = "…"


def to_json(value) -> str:
    return json.dumps(value, cls=DjangoJSONEncoder, ensure_ascii=False, default=str)


def tool_result(data, *, is_error: bool = False, hint: str = "", protect_nested_lists: bool = False) -> dict:
    """The ``CallToolResult`` of ``data``. An object or list over ``MAX_RESULT_CHARS`` is cut inside (``fit``), with
    ``hint`` (what to do about it, per tool) as its ``truncation_hint``; a long plain text is cut at the end."""
    text = data if isinstance(data, str) else to_json(data)
    if len(text) > MAX_RESULT_CHARS:
        if isinstance(data, str):
            return _text_result(_cut_text(text, MAX_RESULT_CHARS), is_error)
        fitted = fit(json.loads(text), hint, protect_nested_lists=protect_nested_lists)
        return _text_result(to_json(fitted), is_error)
    result = _text_result(text, is_error)
    if isinstance(data, dict) and not is_error:
        result["structuredContent"] = json.loads(text)
    return result


def cut_hint(tool) -> str:
    """The ``truncation_hint`` of ``tool``'s cut answers: what was cut, what to do instead, never to write it back."""
    if tool.access == READ:
        lead = "The answer was too long, so the values listed in truncated_fields are cut."
    else:
        lead = "The call ran; only its answer was too long, so the values listed in truncated_fields are cut."
    never = "Never send a cut value back in a write: it is refused."
    return " ".join(part for part in (lead, CUT_HINTS.get(tool.name), never) if part)


def _text_result(text: str, is_error: bool) -> dict:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def _cut_text(text: str, keep: int) -> str:
    return f"{text[:keep]} …{CUT_MARK}: {len(text) - keep} more characters]"


def fit(value, hint: str = "", *, omitted=(), protect_nested_lists=False) -> dict:
    """Fit a reply, keeping disclosures for fields the tool already omitted through every shortening step."""
    if omitted:
        result = {**value, "truncated_fields": list(omitted), "truncation_hint": hint}
        if len(to_json(result)) <= MAX_RESULT_CHARS:
            return result
    steps = [(text, None) for text in TEXT_STEPS] + [(TEXT_STEPS[-1], items) for items in LIST_STEPS]
    for text_cap, item_cap in steps:
        cuts = list(omitted)
        shrunk = _shrink(value, "", cuts, text_cap, item_cap, protect_nested_lists)
        if len(cuts) > MAX_LISTED_CUTS:
            cuts = [*cuts[:MAX_LISTED_CUTS], f"… and {len(cuts) - MAX_LISTED_CUTS} more"]
        result = {**shrunk} if isinstance(shrunk, dict) else {"result": shrunk}
        result.update(truncated_fields=cuts, truncation_hint=hint)
        if len(to_json(result)) <= MAX_RESULT_CHARS:
            return result
    return {
        "truncated_fields": [*omitted, "(the whole result)"],
        "truncation_hint": f"The result is too large to show. {hint}",
    }


def _shrink(value, path: str, cuts: list, text_cap: int, item_cap: int | None, protect_nested_lists: bool):
    if isinstance(value, str):
        if len(value) <= text_cap:
            return value
        cuts.append(path or "(text)")
        return _cut_text(value, text_cap)
    if isinstance(value, dict):
        return {
            key: _shrink(item, f"{path}.{key}" if path else str(key), cuts, text_cap, item_cap, protect_nested_lists)
            for key, item in value.items()
        }
    if isinstance(value, list):
        kept = value if item_cap is None else value[:item_cap]
        if len(kept) < len(value):
            # Block IDs guard the outer list only. A shorter FAQ, table or sponsor list inside a
            # retained block would still look valid. Withhold it using the existing write refusal marker.
            if protect_nested_lists and "[" in path:
                cuts.append(path)
                return (
                    f"{CUT_MARK}: list of {len(value)} items. Read the complete block with cms_get_page and block_id.]"
                )
            cuts.append(f"{path or '(list)'} (the first {len(kept)} of {len(value)} items)")
        return [
            _shrink(item, f"{path}[{index}]", cuts, text_cap, item_cap, protect_nested_lists)
            for index, item in enumerate(kept)
        ]
    return value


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


def redacted_key(name):
    return name in {"content_base64", "profile_image", "code", "otp"} or bool(SENSITIVE_FIELD_RE.search(str(name)))


def redact(value):
    """A copy of tool arguments for the audit log, with secret-looking keys masked and the size capped."""
    if isinstance(value, dict):
        return {k: "***" if redacted_key(k) else redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


PRIVATE_RECORD_READS = frozenset(
    {
        "admin.LogEntry.records",
        "core.BackgroundJob.records",
        "helpdesk.IngestRecord.records",
        "mcp_server.McpApproval.records",
        "mcp_server.McpCallLog.records",
        "system_intelligence.AssistantConversationLog.records",
        "system_intelligence.AssistantMessageLog.records",
        "token_blacklist.BlacklistedToken.records",
        "token_blacklist.OutstandingToken.records",
    }
)


def loggable_arguments(arguments: dict) -> dict:
    clean = redact(dict(arguments or {}))
    operation, parameters = clean.get("operation"), clean.get("parameters")
    if isinstance(operation, str) and operation in PRIVATE_RECORD_READS and isinstance(parameters, dict):
        for name in ("query", "filters", "admin_filters"):
            if name in parameters:
                parameters[name] = "***"
    text = to_json(clean)
    if len(text) > MAX_LOGGED_ARGUMENT_CHARS:
        return {"_truncated": text[:MAX_LOGGED_ARGUMENT_CHARS]}
    return json.loads(text)
