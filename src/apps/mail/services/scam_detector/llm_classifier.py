"""Optional AI second opinion for borderline scam emails.

Calls System Intelligence's one AI provider and model (Amazon Bedrock, or an API-key provider in OpenAI-compatible
or Anthropic format) through the tool-free agent. Designed to be best-effort: any failure
(unconfigured AWS or System Intelligence, API error, unparseable output) returns
``None`` so the caller falls back to the deterministic rule result. Never raises.
``assess_email`` never calls it for Sent mail.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from apps.system_intelligence.models import DailyAIUsage, SystemIntelligenceConfig
from apps.system_intelligence.services.agents import run_tool_free_agent
from apps.system_intelligence.services.agents.invocation.errors import is_temperature_deprecated_error
from apps.system_intelligence.services.agents.providers import ModelRoute, resolve_route, route_problem

logger = logging.getLogger(__name__)

_MAX_BODY_CHARS = 4000
_VERDICTS = {"scam", "suspicious", "legitimate"}
_SYSTEM_PROMPT = (
    "You are an email security analyst classifying whether an email is a "
    "phishing or scam attempt. Respond with ONLY a single JSON object and no "
    "other text, no markdown fences, and do not call any tools. Schema: "
    '{"verdict": "scam" | "suspicious" | "legitimate", '
    '"confidence": number from 0 to 1, "risk_score": integer 0-100, '
    '"reasons": array of short strings}.'
)


def llm_review(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Return a normalized AI verdict dict, or None to fall back to the rules."""
    route = resolve_route(SystemIntelligenceConfig.load())
    if route_problem(route):
        return None

    try:
        text = _call_model(_build_prompt(msg), route)
    except Exception:
        logger.warning("Scam AI review call failed; falling back to rule result.", exc_info=True)
        return None

    try:
        data = _parse_json(text)
        if data is None:
            logger.warning("Scam AI review returned unparseable output; falling back to rule result.")
            return None
        return _normalize(data)
    except Exception:
        logger.warning("Scam AI review output could not be used; falling back to rule result.", exc_info=True)
        return None


def _build_prompt(msg: dict[str, Any]) -> str:
    body = (msg.get("text") or msg.get("html") or "")[:_MAX_BODY_CHARS]
    return (
        f"From: {msg.get('from_name', '')} <{msg.get('from_email', '')}>\n"
        f"Reply-To: {msg.get('reply_to', '')}\n"
        f"Subject: {msg.get('subject', '')}\n"
        f"Authentication-Results: {msg.get('authentication_results', '')}\n\n"
        f"Body:\n{body}"
    )


def _call_model(prompt: str, route: ModelRoute) -> str:
    call = {
        "system_text": _SYSTEM_PROMPT,
        "input_data": prompt,
        "aws_config": route.aws_config,
        "model_id": route.model_id,
        "max_tokens": 512,
        "temperature": 0.0,
        "agent_name": "mail_scam_review",
        "provider": route.provider,
    }
    try:
        result = run_tool_free_agent(**call)
    except Exception as exc:
        if not is_temperature_deprecated_error(exc):
            raise
        result = run_tool_free_agent(**call, include_temperature=False)
    DailyAIUsage.record(
        feature=DailyAIUsage.Feature.MAIL, provider=route.provider, model_id=route.model_id, usage=result.usage
    )
    return result.text


def _parse_json(text: str) -> dict[str, Any] | None:
    if not text:
        return None
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        return None
    try:
        data = json.loads(text[start : end + 1])
    except (json.JSONDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _normalize(data: dict[str, Any]) -> dict[str, Any]:
    verdict = str(data.get("verdict", "")).strip().lower()
    if verdict not in _VERDICTS:
        verdict = "suspicious"
    try:
        confidence = max(0.0, min(1.0, float(data.get("confidence", 0))))
    except (TypeError, ValueError, OverflowError):
        confidence = 0.0
    try:
        risk_score = max(0, min(100, int(data.get("risk_score", 0))))
    except (TypeError, ValueError, OverflowError):
        risk_score = 0
    raw_reasons = data.get("reasons")
    if isinstance(raw_reasons, str):
        raw_reasons = [raw_reasons]
    elif not isinstance(raw_reasons, list):
        raw_reasons = []
    reasons = [str(reason).strip() for reason in raw_reasons if str(reason).strip()][:6]
    return {"verdict": verdict, "confidence": confidence, "risk_score": risk_score, "reasons": reasons}
