"""Model facts that differ by provider: whether a model accepts a custom temperature."""

import re

# Claude families with adaptive thinking reject custom sampling, whatever API serves them.
_FIXED_SAMPLING_CLAUDE = re.compile(
    r"(?:^|[/.:])claude-(?:fable-5|mythos-(?:5|preview)|opus-(?:5|4-[78])|sonnet-5)(?:[-.:/@]|$)"
)
# OpenAI reasoning models accept only the default temperature; Kimi thinking models fix sampling too.
_FIXED_SAMPLING_OPENAI = re.compile(r"(?:^|/)(?:o[1-9](?:-|$)|gpt-5)|kimi-k2-thinking")


def supports_temperature(model_id: str, provider=None) -> bool:
    if provider is not None and provider.is_bedrock:
        from apps.system_intelligence.services.bedrock.clients.parameters import supports_temperature as bedrock

        return bedrock(model_id)
    normalized = (model_id or "").strip().lower()
    return not (_FIXED_SAMPLING_CLAUDE.search(normalized) or _FIXED_SAMPLING_OPENAI.search(normalized))
