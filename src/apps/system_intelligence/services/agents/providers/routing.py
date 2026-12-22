"""Which provider and model System Intelligence calls, and whether it can be called right now.

Every feature (public chat, past-project AI search, inbox scam review) uses the one provider and model of the active
``SystemIntelligenceConfig``. A missing or disabled provider stops all model calls.
"""

from dataclasses import dataclass
from functools import cached_property

from apps.core.models import AWSCredentialConfig
from apps.system_intelligence.models import LLMProviderConfig
from apps.system_intelligence.services.bedrock.models.catalog import normalize_bedrock_model_id

from ..invocation.errors import SystemIntelligenceAgentError

NO_PROVIDER = "Select an AI provider in System Intelligence → Assistant Settings first."
NO_MODEL = "No AI model is configured. Select one in System Intelligence → Assistant Settings first."
NO_AWS = "AWS credentials are not configured. Add an active AWS Credential Config first."
DISABLED = 'The AI provider "{name}" is disabled.'
NO_KEY = 'The AI provider "{name}" has no API key installed.'

__all__ = ["ModelRoute", "ProviderConfigurationError", "resolve_route", "route_problem"]


class ProviderConfigurationError(SystemIntelligenceAgentError):
    """The configured provider cannot be called. The message is fixed text, safe to show to staff."""


@dataclass(frozen=True)
class ModelRoute:
    provider: LLMProviderConfig | None
    model_id: str

    @property
    def is_bedrock(self) -> bool:
        return self.provider is not None and self.provider.is_bedrock

    @cached_property
    def aws_config(self) -> AWSCredentialConfig | None:
        """Only an enabled, explicitly selected Bedrock provider needs the site credentials."""
        if self.is_bedrock and self.provider.is_enabled and self.model_id:
            return AWSCredentialConfig.load()
        return None

    @property
    def label(self) -> str:
        return self.provider.name if self.provider else "No provider"

    @property
    def log_model_id(self) -> str:
        """The model as recorded in audit logs: the Bedrock id, or ``<preset>/<model>`` for other providers."""
        if self.provider is None:
            return ""
        if self.is_bedrock or not self.model_id:
            return self.model_id
        return f"{self.provider.preset}/{self.model_id}"[:256]

    @property
    def cache_key(self) -> str:
        """Identity for per-model caches (the temperature fallback): providers may share model names."""
        return self.model_id if self.provider is None else f"provider:{self.provider.pk}:{self.model_id}"


def resolve_route(config) -> ModelRoute:
    provider, model_id = config.route_for()
    if provider is not None and provider.is_bedrock:
        return ModelRoute(provider, normalize_bedrock_model_id(model_id))
    return ModelRoute(provider, (model_id or "").strip())


def route_problem(route: ModelRoute, *, aws_config=None) -> str:
    """Why *route* cannot be called (fixed text), or ``""``. Cheap: reads no secret and makes no network call."""
    if not route.model_id:
        return NO_MODEL
    if route.provider is None:
        return NO_PROVIDER
    if not route.provider.is_enabled:
        return DISABLED.format(name=route.provider.name)
    if route.is_bedrock:
        if aws_config is None:
            aws_config = route.aws_config
        return "" if aws_config and aws_config.is_configured else NO_AWS
    if not route.provider.key_configured:
        return NO_KEY.format(name=route.provider.name)
    return ""
