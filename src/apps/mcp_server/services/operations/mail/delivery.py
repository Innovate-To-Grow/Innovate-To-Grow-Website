"""Notification Delivery never accepts or serializes provider secrets."""

from apps.core.models import AWSCredentialConfig, EmailServiceConfig, SMTPProviderConfig
from apps.core.services.aws.sms import clear_origination_number_cache
from apps.mail.admin.settings import admin, providers
from apps.mail.admin.settings.admin.access import _require_mail_access

from ...tools.admin.bridge.form_data import current_data, to_form_data
from ...tools.core import ToolError
from ..adapters.forms import DELIVERY
from ..framework.dispatch import messages
from ..framework.registry import FLAG, TEXT, Plan, register_operation
from .rates import MAIL

PROVIDER = {"enum": providers.Provider.values}
EDIT_FIELDS = {
    "email": {
        "name": TEXT,
        "from_name": {"type": "string"},
        "from_email": TEXT,
        "provider": PROVIDER,
        "is_active": FLAG,
    },
    "aws": {"name": TEXT, "is_active": FLAG, "default_region": TEXT, "sms_message_template": {"type": "string"}},
}
CONFIGS = (EmailServiceConfig, AWSCredentialConfig, SMTPProviderConfig)


def lock_settings(inv):
    _require_mail_access(inv.request)
    for model in CONFIGS:
        inv.ctx.bind_rows(model.objects.select_for_update().order_by("pk"))


@register_operation(
    "delivery.settings",
    "Read notification settings and sending method readiness.",
    MAIL,
    permission="view",
    read=True,
    routes=("mail_settings", "mail_sending_method"),
)
def settings(inv):
    _require_mail_access(inv.request)
    email = EmailServiceConfig.load()
    available = {
        p: {"problem": providers.provider_problem(email, p), "from_email": providers.switch_from_email(email, p)}
        for p in providers.Provider.values
    }
    current = {
        k: {field: getattr(config, field) for field in EDIT_FIELDS[k]}
        for k, config in (("email", email), ("aws", AWSCredentialConfig.load()))
    }
    return Plan({"in_use": providers.in_use_label(email), "providers": available, **current})


@register_operation(
    "delivery.configure",
    "Edit sender, service selection and AWS delivery settings. Configure credentials in Admin.",
    MAIL,
    permission="view",
    fields={
        k: {"type": "object", "properties": v, "minProperties": 1, "additionalProperties": False}
        for k, v in EDIT_FIELDS.items()
    },
    optional=tuple(EDIT_FIELDS),
    opt_ins=DELIVERY,
    routes=("mail_settings_edit",),
)
def edit(inv):
    if not inv.params:
        raise ToolError("Supply email or aws settings.")
    lock_settings(inv)
    configs = [admin._editable_config(m) for m in CONFIGS]
    for prefix, cls, instance in zip(
        ("email", "aws", "smtp"),
        (admin.EmailDeliveryForm, admin.AwsDeliveryForm, admin.SMTPDeliveryForm),
        configs,
        strict=True,
    ):
        blank = cls(instance=instance)
        values = inv.params.get(prefix, {})
        data = current_data(blank, skip=set(values) | {"password"}) | to_form_data(blank.fields, values)
        for key, value in data.items():
            inv.request.POST[f"{prefix}-{key}"] = str(value)
    forms = admin._delivery_forms(inv.request, *configs)
    bound = [forms["email_form"], forms["aws_form"], forms["smtp_form"] if forms["smtp_enabled"] else None]

    def validate():
        for form in bound:
            if form and not form.is_valid():
                raise ToolError(f"Review {form.prefix} settings in Admin. Invalid fields: {', '.join(form.errors)}.")

    validate()

    def commit():
        if not admin._save_delivery_forms(inv.request, *bound):
            validate()
            raise ToolError("Admin could not activate those settings.")
        return {"saved": True}

    return Plan(inv.params, commit)


@register_operation(
    "delivery.switch",
    "Switch the site's email provider and apply the required From address.",
    MAIL,
    permission="view",
    fields={"provider": PROVIDER},
    opt_ins=DELIVERY,
    routes=("mail_settings_use_provider",),
)
def switch(inv):
    lock_settings(inv)
    config = EmailServiceConfig.load()
    provider = inv.params["provider"]
    if config.provider != provider or config._state.adding:
        if error := providers.provider_problem(config, provider):
            raise ToolError(error)
    sender = providers.switch_from_email(config, provider)
    inv.ctx.bind_state(sender)

    def commit():
        providers.switch_provider(inv.request, provider, config)
        return messages(inv.request)

    return Plan({"provider": provider, "from_email": sender}, commit)


@register_operation(
    "delivery.refresh_numbers",
    "Clear the cached AWS origination numbers.",
    MAIL,
    permission="view",
    opt_ins=DELIVERY,
    routes=("mail_settings",),
)
def refresh(inv):
    _require_mail_access(inv.request)

    def commit():
        clear_origination_number_cache()
        return {"cleared": True}

    return Plan({}, commit)
