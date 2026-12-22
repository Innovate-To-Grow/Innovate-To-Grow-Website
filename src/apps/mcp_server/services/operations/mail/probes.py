"""Approved test sends using the same provider readiness and address checks as Notification Delivery."""

from apps.core.models import EmailServiceConfig
from apps.mail.admin.settings import providers
from apps.mail.admin.settings.admin import test_send

from ...tools.core import ToolError
from ..adapters.forms import DELIVERY
from ..framework.registry import TEXT, Plan, register_operation
from .delivery import PROVIDER, lock_settings
from .rates import MAIL


@register_operation(
    "delivery.test_email",
    "Send one real test email through the current or selected provider.",
    MAIL,
    permission="view",
    fields={"recipient": TEXT, "provider": PROVIDER},
    optional=("provider",),
    opt_ins=DELIVERY,
    routes=(
        "mail_settings_test_email",
        "mail_settings_test_email_provider",
        "core_awscredentialconfig_test_email_list",
        "core_awscredentialconfig_test_email",
    ),
)
def email(inv):
    lock_settings(inv)
    config = EmailServiceConfig.load()
    provider = inv.params.get("provider", config.provider)
    target = inv.params["recipient"].strip()
    if error := test_send._recipient_error(target) or providers.provider_problem(config, provider):
        raise ToolError(error)
    candidate = providers.as_provider(config, provider)
    inv.ctx.bind_state(candidate.source_address)

    def commit():
        via = test_send._send_test_email(config=candidate, recipient=target)
        return {"sent_via": via}

    return Plan({"recipient": target, "provider": provider, "from": candidate.source_address}, commit)


@register_operation(
    "delivery.test_sms",
    "Send one real test SMS.",
    MAIL,
    permission="view",
    opt_ins=DELIVERY,
    fields={"country_code": {"type": "string", "pattern": r"^\+[1-9][0-9]{0,2}$"}, "recipient": TEXT},
    optional=("country_code",),
    routes=("mail_settings_test_sms", "core_awscredentialconfig_test_sms_list", "core_awscredentialconfig_test_sms"),
)
def sms(inv):
    lock_settings(inv)
    phone = test_send._normalize_phone_number(inv.params.get("country_code", "+1"), inv.params["recipient"].strip())
    if not phone:
        raise ToolError("Please provide a phone number.")

    def commit():
        test_send._send_test_sms(phone_number=phone)
        return {"sent": True}

    return Plan({"recipient": phone}, commit)
