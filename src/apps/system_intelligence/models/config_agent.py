"""The first fields of ``SystemIntelligenceConfig``: the config's name and active flag, and the one AI provider and
model every System Intelligence feature calls (blank provider = Amazon Bedrock). An abstract base, so the model keeps
its fields in the same order: Django orders fields by creation, and these are created before the model's own."""

from django.db import models

from apps.core.models import ProjectControlModel

PROVIDER_FIELDS = ("provider",)
BEDROCK_HELP = "Blank uses Amazon Bedrock with the active AWS Credential Config."


class ModelConfigFields(ProjectControlModel):
    name = models.CharField(
        max_length=128,
        default="Default",
        verbose_name="Config Name",
        help_text="A label to identify this configuration.",
    )
    is_active = models.BooleanField(
        default=False,
        verbose_name="Active",
        help_text="Only one config can be active. Activating this will deactivate others.",
    )
    provider = models.ForeignKey(
        "system_intelligence.LLMProviderConfig",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="AI Provider",
        help_text="Provider of the AI Model, for every System Intelligence feature (public assistant, past-project "
        f"AI search, inbox scam review). {BEDROCK_HELP}",
    )
    model_id = models.CharField(
        max_length=256,
        blank=True,
        default="us.anthropic.claude-sonnet-4-20250514-v1:0",
        verbose_name="AI Model",
        help_text="The one model every System Intelligence feature uses: a Bedrock model or inference profile ID, "
        "or the provider's model name.",
    )

    class Meta:
        abstract = True

    def route_for(self):
        """The ``(provider, model_id)`` pair every feature calls; ``provider`` is ``None`` for Amazon Bedrock."""
        return self.provider, self.model_id
