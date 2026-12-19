import asyncio
from dataclasses import dataclass
from typing import Any

from apps.core.models import AWSCredentialConfig

from ..definition.agent_builder import build_model_settings
from ..definition.litellm import build_litellm_model, litellm_call_args
from .events import usage_event


@dataclass
class AgentTextResult:
    text: str
    usage: dict[str, int]


def runner_class():
    from agents import Runner

    return Runner


def build_run_config():
    from agents import RunConfig

    return RunConfig(trace_include_sensitive_data=False)


def run_tool_free_agent(
    *,
    system_text: str,
    input_data: str | list[dict[str, str]],
    aws_config: AWSCredentialConfig,
    model_id: str,
    max_tokens: int,
    temperature: float | None,
    include_temperature: bool = True,
    agent_name: str = "system_intelligence_tool_free",
    provider=None,
) -> AgentTextResult:
    """One tool-free model call. *provider* ``None`` calls Bedrock with *aws_config*; otherwise that provider."""
    return asyncio.run(
        run_tool_free_agent_async(
            system_text=system_text,
            input_data=input_data,
            aws_config=aws_config,
            model_id=model_id,
            max_tokens=max_tokens,
            temperature=temperature,
            include_temperature=include_temperature,
            agent_name=agent_name,
            provider=provider,
        )
    )


async def run_tool_free_agent_async(
    *,
    system_text: str,
    input_data: str | list[dict[str, str]],
    aws_config: AWSCredentialConfig,
    model_id: str,
    max_tokens: int,
    temperature: float | None,
    include_temperature: bool = True,
    agent_name: str = "system_intelligence_tool_free",
    provider=None,
) -> AgentTextResult:
    from agents import Agent

    model = build_litellm_model(aws_config=aws_config, model_id=model_id, provider=provider)
    agent = Agent(
        name=agent_name,
        instructions=system_text,
        model=model,
        model_settings=build_model_settings(
            max_tokens=max_tokens,
            temperature=temperature,
            include_temperature=include_temperature,
            extra_args=litellm_call_args(aws_config, provider),
            model_id=model_id,
            provider=provider,
        ),
        tools=[],
    )
    result = await runner_class().run(
        agent,
        input=input_data,
        max_turns=1,
        run_config=build_run_config(),
    )
    return AgentTextResult(
        text=str(getattr(result, "final_output", "") or "").strip(),
        usage=usage_payload(getattr(getattr(result, "context_wrapper", None), "usage", None)),
    )


def usage_payload(usage: Any) -> dict[str, int]:
    event = usage_event(usage) or {}
    return {
        "inputTokens": int(event.get("inputTokens") or 0),
        "outputTokens": int(event.get("outputTokens") or 0),
        "totalTokens": int(event.get("totalTokens") or 0),
    }
