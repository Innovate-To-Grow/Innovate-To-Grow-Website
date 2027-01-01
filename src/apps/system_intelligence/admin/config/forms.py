"""One provider and model for all features. Only an enabled Bedrock selection needs the AWS catalog."""

import logging

from django import forms
from unfold.widgets import UnfoldAdminTextareaWidget

from apps.system_intelligence.models import LLMProviderConfig, SystemIntelligenceConfig
from apps.system_intelligence.services.agents.providers.presets import suggested_models

from .provider_forms import ModelIdInput

logger = logging.getLogger(__name__)

NOT_IN_BEDROCK = "This is not an available Bedrock model. Choose another provider for non-Bedrock models."
MODEL_REQUIRED = "Enter the model this AI provider should use."


class SystemIntelligenceConfigForm(forms.ModelForm):
    model_id = forms.CharField(
        required=False,
        max_length=256,
        label="AI Model",
        help_text="Bedrock model or inference profile ID, or the model name of the AI Provider "
        "(e.g. deepseek-chat, kimi-k2-0905-preview). Every System Intelligence feature uses it.",
    )

    class Meta:
        model = SystemIntelligenceConfig
        fields = "__all__"
        widgets = {
            "public_assistant_system_prompt": UnfoldAdminTextareaWidget(attrs={"rows": 8}),
            "public_assistant_unavailable_message": UnfoldAdminTextareaWidget(attrs={"rows": 3}),
            "public_assistant_welcome_message": UnfoldAdminTextareaWidget(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._bedrock_ids = None
        self.fields["model_id"].widget = ModelIdInput(suggestions=self._provider_suggestions())

    def _bedrock_suggestions(self):
        """Live Bedrock catalog as ``(model_id, "Group · Name")``; empty (and no catalog check) if unreadable."""
        try:
            from apps.system_intelligence.services.bedrock import get_available_models

            grouped = get_available_models()
        except Exception:
            logger.debug("Could not fetch Bedrock models for System Intelligence config choices", exc_info=True)
            return []
        entries = [(model_id, f"Bedrock · {group} · {name}") for group, models in grouped for model_id, name in models]
        self._bedrock_ids = {model_id for model_id, _label in entries} or None
        return entries

    def _provider_suggestions(self):
        provider_id = self["provider"].value() if "provider" in self.fields else self.instance.provider_id
        entries, seen = [], set()
        for provider in LLMProviderConfig.objects.order_by("name"):
            if provider.is_bedrock:
                if provider.is_enabled and str(provider.pk) == str(provider_id):
                    entries.extend(self._bedrock_suggestions())
                continue
            for name in suggested_models(provider.preset):
                if (provider.pk, name) not in seen:
                    seen.add((provider.pk, name))
                    entries.append((name, f"{provider.name} · {name}"))
        return entries

    def clean_public_assistant_starter_questions(self):
        questions = self.cleaned_data["public_assistant_starter_questions"]
        if questions is None:
            return []
        if not isinstance(questions, list) or not all(isinstance(question, str) for question in questions):
            raise forms.ValidationError('Enter a JSON list of questions, for example ["When is the next event?"].')
        return questions

    def clean(self):
        cleaned = super().clean()
        provider = cleaned.get("provider") if "provider" in self.fields else self.instance.provider
        model_id = cleaned.get("model_id")
        if provider and not model_id:
            self.add_error("model_id", MODEL_REQUIRED)
        elif (
            provider
            and provider.is_bedrock
            and self._bedrock_ids is not None
            and model_id not in self._bedrock_ids
            and ("model_id" in self.changed_data or "provider" in self.changed_data)
        ):
            self.add_error("model_id", NOT_IN_BEDROCK)
        return cleaned
