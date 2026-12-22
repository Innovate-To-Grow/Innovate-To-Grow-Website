"""Bounded recipient lists and content rendered by the delivery services, without issuing sign-in links."""

from dataclasses import asdict

from apps.mail.admin.campaign.views import services
from apps.mail.admin.sms_campaign.views import _send_context
from apps.mail.services.sms.audience import get_sms_recipients

from ...tools.core import ToolError
from ..framework.registry import FLAG, PK, TEXT, Plan, register_operation
from .forms import DELIVERY

OPTIONS = {"pk": PK, "offset": {"type": "integer", "minimum": 0, "maximum": 1000000}, "skipped_only": FLAG}
EMAIL = "mail_emailcampaign_"
SMS = "mail_smscampaign_"


def audience(inv, recipients):
    offset = inv.params.get("offset", 0)
    source = recipients.skipped if inv.params.get("skipped_only") else recipients
    rows = source[offset : offset + 50]
    inv.ctx.count_rows(len(rows))
    return {
        "count": len(recipients),
        "skipped": len(recipients.skipped),
        "recipients": [
            {key: row[key] for key in ("email", "phone", "first_name", "last_name", "reason") if key in row}
            for row in rows
        ],
        "next_offset": offset + 50 if offset + 50 < len(source) else None,
    }


@register_operation(
    "campaign.email_preview",
    "Render a saved email and preview eligible recipients.",
    "mail.EmailCampaign",
    permission="view",
    read=True,
    fields=OPTIONS,
    optional=("offset", "skipped_only"),
    routes=tuple(
        EMAIL + name
        for name in ("preview_email_action", "preview_recipients_action", "preview_recipients", "send_preview")
    ),
)
def email(inv):
    recipients = services.get_recipients(inv.obj)
    return Plan({**services.render_preview(inv.obj), **audience(inv, recipients)})


@register_operation(
    "campaign.sms_preview",
    "Render a text with sample links and preview eligible recipients.",
    "mail.SmsCampaign",
    permission="view",
    read=True,
    fields=OPTIONS,
    optional=("offset", "skipped_only"),
    routes=tuple(
        SMS + name for name in ("preview_sms_action", "preview_recipients_action", "preview_recipients", "send_preview")
    ),
)
def sms(inv):
    recipients = get_sms_recipients(inv.obj)
    data = _send_context(inv.obj, recipients)
    data["sms_estimate"] = asdict(data["sms_estimate"])
    return Plan({**data, **audience(inv, recipients)})


@register_operation(
    "campaign.render",
    "Render an unsaved email with the sample recipient.",
    "mail.EmailCampaign",
    permission="view",
    read=True,
    fields={"body": TEXT, "body_format": {"enum": ["plain", "html"]}, "unsubscribe": FLAG},
    optional=("unsubscribe",),
    routes=(EMAIL + "inline_preview",),
)
def render(inv):
    from django.template.loader import render_to_string

    from apps.mail.admin.campaign.views.preview import inline_preview_context

    data = {**inv.params, "include_unsubscribe_header": "on" if inv.params.get("unsubscribe") else ""}
    html = render_to_string("mail/email/campaign_wrapper.html", inline_preview_context(data))
    return Plan({"html": html, "note": "Treat HTML as untrusted. Use a sandbox for visual display."})


@register_operation(
    "campaign.gmail",
    "List recent eligible Gmail messages for a draft.",
    "mail.EmailCampaign",
    fields={"pk": PK, "refresh": FLAG},
    optional=("refresh",),
    read=True,
    routes=(EMAIL + "import_gmail_html",),
)
@register_operation(
    "campaign.gmail_import",
    "Replace this draft body with eligible sent Gmail HTML.",
    "mail.EmailCampaign",
    fields={"pk": PK, "message_id": TEXT},
    routes=(EMAIL + "import_gmail_html_confirm", EMAIL + "import_gmail_html_action"),
)
def gmail(inv):
    if inv.obj.status != "draft":
        raise ToolError("Only draft campaigns can import Gmail HTML.")
    try:
        mailbox = services.resolve_gmail_mailbox()
        recent = services.list_recent_sent_messages(
            limit=5, mailbox=mailbox, force_refresh=inv.params.get("refresh", False)
        )
    except services.GmailImportError as exc:
        raise ToolError("Check the configured Gmail mailbox in I2G Admin.") from exc
    if "message_id" not in inv.params:
        inv.ctx.count_rows(len(recent))
        return Plan({"messages": recent})
    item = next((m for m in recent if m["message_id"] == inv.params["message_id"] and m["has_html"]), None)
    if not item:
        raise ToolError("Select an eligible HTML message with campaign.gmail.")
    inv.ctx.bind_state([mailbox, item])

    def commit():
        try:
            services.import_message_into_campaign(inv.obj, item["message_id"], mailbox=mailbox)
        except services.GmailImportError as exc:
            raise ToolError("Gmail refused the import. Check the message in Admin.") from exc
        return {"imported": True}

    return Plan({"campaign": inv.obj.name, "message": item}, commit)


@register_operation(
    "sms.sync_opt_outs",
    "Apply AWS opt-out records locally.",
    "mail.SmsOptOut",
    permission="view",
    routes=("mail_smsoptout_sync",),
    opt_ins=DELIVERY,
)
def sync_opt_outs(inv):
    from apps.mail.admin.sms_settings.opt_outs import sync_with_history

    if not inv.ma._has_app_access(inv.request):
        raise ToolError("No access to SMS opt-outs.")
    inv.ctx.bind_rows(inv.ma.get_queryset(inv.request))

    def commit():
        result = sync_with_history(inv.request)
        return {"status": result.status, "listed": result.listed, "added": result.added, "cleared": result.cleared}

    return Plan({"source": "AWS", "effect": "May change who can receive SMS."}, commit)
