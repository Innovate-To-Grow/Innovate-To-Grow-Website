"""Use the same account keys, sender selection and quoting as Inbox. Bodies and subjects stay in Admin."""

from django.urls import reverse

from apps.mail.admin.inbox import helpers, workflows
from apps.mail.admin.inbox import services as api
from apps.mail.admin.settings.admin.access import _require_mail_access
from apps.mail.services.inbox.sending.reply import REPLY_INVALID_ADDRESS_MESSAGE, validated_cc

from ...oauth.urls import issuer
from ...tools.core import ToolError
from ..adapters.forms import DELIVERY
from ..framework.registry import TEXT, Plan, register_operation
from .delivery import lock_settings
from .rates import MAIL

ACCOUNT = {"type": "string", "maxLength": 300}
FOLDER = {"enum": list(api.INBOX_FOLDER_CHOICES)}
LIST = {"account": ACCOUNT, "folder": FOLDER, "limit": {"enum": list(api.INBOX_LIMIT_CHOICES)}, "cursor": TEXT}
MESSAGE = {"uid": {"type": "string", "pattern": "^[A-Za-z0-9_+=.-]{1,512}$"}, "account": ACCOUNT}
REPLY = {"to_email": TEXT, "cc_email": TEXT, "sender": TEXT, "subject": TEXT}


def metadata(msg, folder):
    url = reverse("admin:mail_inbox_detail", args=[msg["uid"]])
    return {
        "admin_url": issuer() + helpers.with_query(url, account=msg.get("account"), folder=folder),
        **{k: msg.get(k) for k in ("uid", "account", "account_address", "date", "from_email", "has_attachments")},
        "unread": not msg["is_seen"] if "is_seen" in msg else None,
    }


def page(inv, refresh=False):
    data = workflows.mailbox_page(**inv.params, force_refresh=refresh)
    rows = data["inbox_messages"]
    inv.ctx.count_rows(len(rows))
    return {
        "account": data["selected_account"],
        "accounts": [{"key": a.key, "address": a.address} for a in data["inbox_accounts"]],
        "stale": data["showing_stale"],
        "busy": bool(data["busy_message"]),
        "error": data["error_message"],
        "messages": [metadata(msg, data["folder"]) for msg in rows],
        "cursor": data["older_cursor"] if data["has_older"] else None,
    }


@register_operation(
    "inbox.list",
    "Browse Inbox or Sent metadata. Open the authenticated detail link for message text.",
    MAIL,
    permission="view",
    read=True,
    fields=LIST,
    optional=tuple(LIST),
    routes=("mail_inbox_list", "mail_inbox_fragment"),
)
@register_operation(
    "inbox.refresh",
    "Retry all configured inbox accounts and refresh mailbox status.",
    MAIL,
    permission="view",
    fields=LIST,
    optional=tuple(LIST),
    routes=("mail_inbox_fragment",),
)
def listing(inv):
    _require_mail_access(inv.request)
    if inv.name == "inbox.refresh":
        return Plan({"retry": "all accounts"}, lambda: page(inv, True))
    return Plan(page(inv))


def fetch(inv):
    _require_mail_access(inv.request)
    folder = inv.params.get("folder", "INBOX")
    try:
        msg = api.fetch_inbox_message(inv.params["uid"], folder=folder, account=inv.params["account"].strip())
    except api.InboxError as exc:
        raise ToolError(helpers.message_load_error(exc)) from exc
    inv.ctx.count_rows(1)
    return msg, folder


@register_operation(
    "inbox.message",
    "Review message metadata, sender choices and the private message link.",
    MAIL,
    permission="view",
    read=True,
    fields={**MESSAGE, "folder": FOLDER},
    optional=("folder",),
    routes=("mail_inbox_detail", "mail_inbox_detail_fragment"),
)
@register_operation(
    "inbox.assess",
    "Run the Admin scam assessment. May use a billable AI review.",
    MAIL,
    permission="view",
    fields={**MESSAGE, "folder": FOLDER},
    optional=("folder",),
    routes=("mail_inbox_detail",),
)
def message(inv):
    msg, folder = fetch(inv)
    data = metadata(msg, folder)
    if inv.name == "inbox.assess":
        inv.ctx.bind_state(msg)

        def commit():
            result = helpers.cached_assessment(msg, folder=folder)
            return {"risk_level": result["risk_level"], "admin_url": data["admin_url"]}

        return Plan(data, commit)
    senders = workflows.reply_senders(msg)
    return Plan(
        {
            **data,
            "senders": [{"key": s.key, "label": s.label} for s in senders["senders"]],
            "selected_sender": senders["selected_sender"],
            "next_step": "Read the original subject and body in Admin.",
        }
    )


@register_operation(
    "inbox.reply",
    "Send a real reply including the original quoted message. Review the original in Admin.",
    MAIL,
    permission="view",
    fields={**MESSAGE, "reply_body": TEXT, **REPLY},
    optional=tuple(REPLY),
    opt_ins=DELIVERY,
    routes=("mail_inbox_reply", "mail_inbox_reply_fragment"),
)
def reply(inv):
    msg, folder = fetch(inv)
    lock_settings(inv)
    context = workflows.reply_senders(msg)
    params = {"sender": context["selected_sender"], **inv.params}
    fields = workflows.reply_fields(params, msg, helpers.build_reply_subject(msg["subject"]))
    if not fields["reply_body"]:
        raise ToolError("Reply body cannot be empty.")
    cc = validated_cc(fields["to_email"], fields["cc_email"])
    if cc is None:
        raise ToolError(REPLY_INVALID_ADDRESS_MESSAGE)
    identities = {sender.key: sender.label for sender in context["senders"]}
    if fields["sender"] != api.DEFAULT_SENDER and fields["sender"] not in identities:
        raise ToolError("Sender unavailable.")
    inv.ctx.bind_state([msg, fields, identities])

    def commit():
        if error := workflows.send_quoted_reply(msg, fields):
            raise ToolError(error)
        return {"sent_to": fields["to_email"], "cc": cc}

    return Plan(
        {
            "original": metadata(msg, folder),
            "to": fields["to_email"],
            "cc": cc,
            "from": identities.get(fields["sender"], context["from_address"]),
            "includes_original": True,
        },
        commit,
    )
