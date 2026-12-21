"""D-9: ``get_email_monitoring_summary``, the headline of I2G Admin's Email Monitoring Overview, read-only: the message,
attempt and bounce figures for a time range and provider, the email channel's delivery rate now, and whether the
monitoring and the bounce processor run. Every address, mailbox, subject and raw provider message stays out: the
latest error comes as its time, category, kind, code and HTTP status only. The account, credential, provider, rate
and inbox pages stay in I2G Admin."""

from django.conf import settings
from django.urls import reverse

from apps.core.utils.access import user_can_access_app
from apps.mail.services.email_monitoring.dashboard import health, overview, scope
from apps.mcp_server.services.oauth.urls import issuer

from ..core import PermissionDeniedError, Tool, ToolError, register

RANGES = (*scope.PRESETS, "custom")
ERROR_FIELDS = ("at", "category", "kind", "code", "http_status")
SCAN_FIELDS = ("enabled", "active", "level", "next_scan_at", "every", "catch_up", "scan_running")
DAY = {"type": "string", "format": "date", "description": "YYYY-MM-DD, for range 'custom'."}
SCHEMA = {
    "properties": {
        "range": {"type": "string", "enum": list(RANGES), "description": "Default 7d."},
        "provider": {"type": "string", "enum": list(scope.PROVIDERS), "description": "Default: every provider."},
        "start": DAY,
        "end": DAY,
    }
}


def monitoring_summary(ctx, arguments: dict) -> dict:
    unknown = sorted(set(arguments) - set(SCHEMA["properties"]))
    if unknown:
        raise ToolError(f"Unknown arguments: {', '.join(unknown)}.")
    if arguments.get("range") not in (None, *RANGES) or arguments.get("provider") not in (None, *scope.PROVIDERS):
        raise ToolError(f"'range' is one of {', '.join(RANGES)}; 'provider' one of {', '.join(scope.PROVIDERS)}.")
    if not user_can_access_app(ctx.user, "mail"):
        raise PermissionDeniedError("I2G Admin does not allow you to view Email Monitoring.")
    current = scope.parse_scope({key: value for key, value in arguments.items() if value is not None})
    if current.errors:
        raise ToolError(" ".join(current.errors))
    figures = overview.overview(current)
    latest = figures["latest_error"]
    return {
        "range": {
            "label": current.label,
            "start": current.start,
            "end": current.end,
            "provider": scope.PROVIDERS.get(current.provider, "All providers"),
        },
        "messages": figures["messages"],
        "attempts": figures["attempts"],
        "bounces": figures["bounces"],
        "latest_error": {key: latest[key] for key in ERROR_FIELDS} if latest else None,
        "send_rate": overview.send_rate(),
        "monitoring": _monitoring(),
        "dashboard_url": issuer() + reverse("admin:mail_email_monitoring"),
    }


def _monitoring() -> dict:
    bounces = health.bounce_processing()
    state = bounces["state"]
    return {
        "telemetry_enabled": bool(settings.EMAIL_MONITORING["telemetry_enabled"]),
        "began": scope.monitoring_began(),
        "bounce_processing": {
            **{key: bounces[key] for key in SCAN_FIELDS},
            "last_success_at": state.last_success_at if state else None,
            "consecutive_failures": state.consecutive_failures if state else 0,
        },
    }


register(
    Tool(
        name="get_email_monitoring_summary",
        title="Summarize email delivery",
        description=(
            "The headline figures of I2G Admin's Email Monitoring: messages sent, accepted, failed, uncertain and "
            "bounced, provider attempts and throttling, bounce reports, the latest error's kind and code, the email "
            "channel's delivery rate now, and whether monitoring and bounce processing run. For a range (24h, 7d, "
            "30d, or custom with start and end) and optionally one provider. No addresses, mailboxes or message "
            "text; review single emails in I2G Admin."
        ),
        handler=monitoring_summary,
        input_schema=SCHEMA,
    )
)
