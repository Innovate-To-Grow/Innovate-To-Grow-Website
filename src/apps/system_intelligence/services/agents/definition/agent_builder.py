"""The model settings of one tool-free agent call."""

from typing import Any

from ..providers.capabilities import supports_temperature
from ..providers.litellm_args import wants_stream_usage


def build_model_settings(
    *,
    max_tokens: int,
    temperature: float | None,
    include_temperature: bool,
    extra_args: dict[str, Any] | None = None,
    model_id: str = "",
    provider=None,
):
    from agents import ModelSettings

    kwargs: dict[str, Any] = {"max_tokens": max_tokens}
    if include_temperature and supports_temperature(model_id, provider):
        kwargs["temperature"] = temperature
    if wants_stream_usage(provider):
        kwargs["include_usage"] = True
    if extra_args:
        # Threaded into litellm.acompletion(**kwargs) by LitellmModel; carries the per-call
        # Bedrock AWS credentials (or a provider's timeout) so we never mutate os.environ.
        kwargs["extra_args"] = extra_args
    return ModelSettings(**kwargs)
