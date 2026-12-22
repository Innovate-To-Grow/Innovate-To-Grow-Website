from apps.mail.admin.settings import rates
from apps.mail.admin.settings.admin.access import _require_mail_access

from ...tools.admin.bridge.form_data import current_data, form_errors, to_form_data
from ...tools.core import ToolError
from ..adapters.forms import DELIVERY
from ..framework.dispatch import messages
from ..framework.registry import VALUES, Plan, register_operation

MAIL = "mail.EmailCampaign"
CHANNEL = {"enum": rates.Channel.values}


def policy_form(channel):
    return rates.DeliveryRatePolicyForm(instance=rates.DeliveryRatePolicy.for_channel(channel))


@register_operation(
    "delivery.rates",
    "Delivery limits, editable policy values and live rate status.",
    MAIL,
    permission="view",
    read=True,
    routes=("mail_delivery_rates", "mail_delivery_rates_status"),
)
def status(inv):
    _require_mail_access(inv.request)
    active = rates.in_use_identities()
    return Plan(
        {
            "channels": [rates.status_payload(s, active) for s in rates.snapshot()],
            "policies": {channel: policy_form(channel).before for channel in rates.Channel.values},
        }
    )


def policy(inv):
    _require_mail_access(inv.request)
    channel = inv.params["channel"]
    rates.DeliveryRatePolicy.objects.select_for_update().filter(channel=channel).exists()
    form = policy_form(channel)
    inv.ctx.bind_state(form.before)
    return form


@register_operation(
    "delivery.rate_policy",
    "Edit a delivery channel's smart rate, manual rate or provider limits.",
    MAIL,
    permission="view",
    opt_ins=DELIVERY,
    fields={"channel": CHANNEL, "values": VALUES},
    routes=("mail_delivery_rates",),
)
def edit(inv):
    blank = policy(inv)
    values = inv.params["values"]
    if set(values) - set(blank.fields):
        raise ToolError("Unknown policy field. See delivery.rates for this channel's fields.")
    data = current_data(blank, skip=values) | to_form_data(blank.fields, values)
    form = rates.DeliveryRatePolicyForm(data, instance=blank.instance)
    if not form.is_valid():
        raise ToolError(str(form_errors(form)))
    return Plan(
        {"changes": form.change_summary()}, lambda: {"changed": rates._save(inv.request, {inv.params["channel"]: form})}
    )


@register_operation(
    "delivery.rate_action",
    "Check external limits, reset smart rate or resume a delivery channel.",
    MAIL,
    permission="view",
    opt_ins=DELIVERY,
    fields={"channel": CHANNEL, "action": {"enum": ["check", "reset", "resume"]}},
    routes=("mail_delivery_rates_action",),
)
def control(inv):
    policy(inv)
    if inv.params["action"] == "check" and not rates.channel_info(inv.params["channel"]).discovers:
        raise ToolError("This provider reports no limits to read.")

    def commit():
        rates.apply_rate_action(inv.request, **inv.params)
        return messages(inv.request)

    return Plan(inv.params, commit)
