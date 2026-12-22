"""Only reviewed, non-secret settings can cross MCP. Installation and credential destinations stay in Admin."""

from ...tools.admin.catalog.admin_parts import inlines
from ...tools.admin.catalog.form_fields import describe_form_field
from ...tools.admin.related.formsets import INLINE_PARAM, edits
from ...tools.admin.writes.save import blank_form
from ...tools.core import ToolError
from ..adapters.forms import DELIVERY, SHEET, form_plan
from ..framework.registry import PK, register_operation
from .providers import AWS, GRAPH, LLM, remove

GMAIL = "core.GmailApiProviderConfig"
GOOGLE = "core.GoogleCredentialConfig"
INBOX = "core.GmailAccessAccount"
SMTP = "core.SMTPProviderConfig"
VERIFY = "core.SendVerificationConfig"
SCOPES = {
    GMAIL: {"core.GmailApiSubject": ("subject",)},
    GRAPH: {"core.MicrosoftGraphMailboxScope": ("mailbox", "permission")},
}
CONFIG = {
    AWS: "name is_active default_region",
    INBOX: "name is_active show_in_inbox reply_enabled",
    GOOGLE: "name is_active",
    SMTP: "name is_active timeout",
    GMAIL: "name is_active credential_mail max_recipients_per_message max_message_bytes",
    GRAPH: "name is_active tenant_id client_id mailbox max_recipients_per_message messages_per_minute_limit "
    "recipients_per_day_limit external_recipients_per_hour_limit internal_recipients_per_hour_limit "
    "access_check_deny_mailbox permission_exception_reference message_trace_enabled",
    VERIFY: "name is_active mode key_version algorithm cost challenge_ttl_seconds destination_hourly_limit "
    "destination_cooldown_seconds sms_daily_limit",
    # The model validates the endpoint and automatically unpins any installed key on a change.
    LLM: "name preset is_enabled api_format base_url request_timeout_seconds",
}
CONSENT = {GOOGLE: SHEET, GMAIL: DELIVERY, GRAPH: DELIVERY, SMTP: DELIVERY, AWS: DELIVERY, INBOX: DELIVERY}
INSTALL_IN_ADMIN = {AWS, INBOX, GOOGLE, SMTP}


def describe_config(ma, request, obj):
    label = ma.model._meta.label
    blank = blank_form(ma, request, obj)
    fields = [
        describe_form_field(name, field)
        for name, field in blank.fields.items()
        if name in CONFIG[label].split() and not field.disabled
    ]
    return {
        "fields": fields,
        "inlines": inlines(ma, request, obj, reviewed=SCOPES.get(label, {})),
        "credentials": "Manage credentials and their destinations in the signed-in provider page.",
    }


def scope_rows(ma, request, obj):
    if not obj:
        return
    scopes = SCOPES.get(ma.model._meta.label, {})
    for cls, inline in ma.get_formsets_with_inlines(request, obj):
        label = inline.model._meta.label
        if label in scopes and inline.has_view_or_change_permission(request, obj):
            query = inline.get_queryset(request).filter(**{cls.fk.name: obj}).order_by("pk")
            for row in query:
                yield row, {"model": label, "pk": str(row.pk), **{k: getattr(row, k) for k in scopes[label]}}


def configure(inv):
    label = inv.ma.model._meta.label
    scopes = SCOPES.get(label, {})
    fields = CONFIG[label].split()
    values = inv.params["values"]
    patches = edits(inv.params)
    if not values and not patches:
        raise ToolError("Specify fields or at least one inline change.")
    if scopes:
        inv.ctx.bind_rows([row for row, _ in scope_rows(inv.ma, inv.request, inv.obj)])
    if "is_active" in values:
        inv.ctx.bind_rows(inv.ma.model.objects.select_for_update().filter(is_active=True))
    preserve = set(blank_form(inv.ma, inv.request, inv.obj).fields) - set(fields)
    plan = form_plan(inv, values, allow=fields, inlines=patches, reviewed=scopes, preserve=preserve)
    if (
        label == LLM
        and inv.obj
        and inv.obj.key_configured
        and set(plan.preview["changed_fields"]) & {"preset", "api_format", "base_url"}
    ):
        plan.preview["warning"] = "Changing the provider endpoint removes its saved key and disables it."
    if label == GMAIL and "credential_mail" in values:
        plan.preview["credential_mail_scope"] = values["credential_mail"]
    plan.preview["related_changes"] = inv.params.get("inlines", [])
    return plan


for label, names in CONFIG.items():
    consent = CONSENT.get(label, ())
    for verb in ("add", "change", "delete"):
        if verb == "add" and label in INSTALL_IN_ADMIN:
            continue
        fields = {} if verb == "add" else {"pk": PK}
        if verb != "delete":
            fields["values"] = {
                "type": "object",
                "properties": {k: {} for k in names.split()},
                "additionalProperties": False,
            }
            if label in SCOPES:
                fields["inlines"] = INLINE_PARAM
        register_operation(
            f"{label}.{verb}",
            f"{verb.title()} {label} using the provider's Admin safeguards.",
            label,
            permission=verb,
            fields=fields,
            optional=("inlines",),
            opt_ins=consent,
        )(remove if verb == "delete" else configure)


@register_operation(
    "site.clear_bypass", "Remove the maintenance bypass password.", "core.SiteMaintenanceControl", fields={"pk": PK}
)
def clear(inv):
    return form_plan(inv, {"clear_bypass_password": True}, allow=("clear_bypass_password",))
