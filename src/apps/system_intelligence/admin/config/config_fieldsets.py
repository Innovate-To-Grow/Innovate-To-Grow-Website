"""The System Intelligence configuration change form, as tabs: one per audience, then the public spend limits."""

from django.utils.translation import gettext_lazy as _

TAB = ["tab"]

CONFIG_FIELDSETS = (
    (None, {"fields": ("name", "is_active")}),
    (
        _("AI Model"),
        {
            "classes": TAB,
            "description": "The one AI provider and model every System Intelligence feature uses: the public "
            "assistant, past-project AI search and the inbox scam review. This is the only place the model is set. "
            "Add and enable a provider under AI Providers, then select it here. A blank provider disables all model "
            "calls. Only Amazon Bedrock uses the site AWS credentials.",
            "fields": ("provider", "model_id"),
        },
    ),
    (
        _("Public Assistant"),
        {
            "classes": TAB,
            "description": "The public, visitor-facing chatbot and past-project AI search. It is tool-free and "
            "read-only: it has no tools and never reaches private data. It uses the AI Model tab's provider and "
            "model.",
            "fields": (
                "public_assistant_enabled",
                "public_assistant_temperature",
                "public_assistant_max_response_tokens",
                "public_assistant_system_prompt",
                "public_assistant_welcome_message",
                "public_assistant_starter_questions",
                "public_assistant_unavailable_message",
            ),
        },
    ),
    (
        _("Public Limits"),
        {
            "classes": TAB,
            "description": "Message size and spend limits for the public chatbot and past-project AI search.",
            "fields": (
                "public_assistant_max_message_chars",
                "public_assistant_max_history_messages",
                "public_assistant_max_history_chars",
                "public_assistant_max_context_chars",
                "public_assistant_max_estimated_input_tokens",
                "public_assistant_ip_token_limit",
                "public_assistant_ip_token_window_seconds",
                "public_assistant_global_token_limit",
                "public_assistant_global_usage",
            ),
        },
    ),
    (
        _("Audit Logging"),
        {"classes": TAB, "fields": ("public_assistant_log_enabled", "public_assistant_log_retention_days")},
    ),
    (_("Info"), {"classes": TAB, "fields": ("id", "created_at", "updated_at")}),
)
