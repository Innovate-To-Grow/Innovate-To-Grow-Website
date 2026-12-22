"""The AI provider admin: Amazon Bedrock and API-key providers."""

from django.contrib import admin
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from apps.core.admin.common.base import BaseModelAdmin
from apps.system_intelligence.models import LLMProviderConfig

from .provider_keys import ProviderKeyActionsMixin


@admin.register(LLMProviderConfig)
class LLMProviderConfigAdmin(ProviderKeyActionsMixin, BaseModelAdmin):
    list_display = ("name", "preset", "endpoint_display", "status_badge", "key_display", "updated_at")
    list_filter = ("preset", "is_enabled")
    search_fields = ("name",)
    fieldsets = (
        (
            None,
            {
                "fields": ("name", "preset", "is_enabled"),
                "description": "Amazon Bedrock uses the active AWS credentials in Site Settings. For other providers, "
                "install and test an API key first. Enable the provider and select it in Assistant Settings.",
            },
        ),
        (_("Custom endpoint"), {"fields": ("api_format", "base_url")}),
        (_("Limits"), {"fields": ("request_timeout_seconds",)}),
        (_("API key"), {"fields": ("key_display", "key_installed_at")}),
        (_("Info"), {"fields": ("id", "created_at", "updated_at")}),
    )
    readonly_fields = ("id", "created_at", "updated_at", "key_display", "key_installed_at")

    @display(description="Status", label={"enabled": "success", "disabled": "danger"})
    def status_badge(self, obj):
        return ("enabled", "Enabled") if obj.is_enabled else ("disabled", "Disabled")

    @display(description="Endpoint")
    def endpoint_display(self, obj):
        if obj.is_bedrock:
            return "Amazon Bedrock"
        return f"{obj.get_api_format_display() if obj.is_custom else ''} {obj.effective_base_url}".strip() or "—"

    @display(description="API Key")
    def key_display(self, obj):
        if obj.is_bedrock:
            return "Site Settings · AWS credentials"
        return f"Installed (ends …{obj.key_hint})" if obj.key_configured else "Not installed"
