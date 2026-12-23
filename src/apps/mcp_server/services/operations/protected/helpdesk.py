"""Ticket workflows reuse the resolved, merged and shadow-mode checks of the queue."""

from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.helpdesk.admin.intake import controls
from apps.helpdesk.admin.tickets import timeline, views
from apps.helpdesk.admin.tickets.actions import ResolveForm
from apps.helpdesk.services import outbound, tickets
from apps.helpdesk.services.outbound import replies
from apps.helpdesk.services.tickets.scrub import scrub_sign_in_links

from ...tools.admin.related.selection import selected_rows
from ...tools.core import ToolError
from ..adapters.forms import DELIVERY
from ..framework.dispatch import messages
from ..framework.registry import PK, PKS, TEXT, Plan, register_operation

TICKET = "helpdesk.Ticket"


@register_operation(
    "helpdesk.timeline",
    "View a ticket's messages and internal notes without marking it read.",
    TICKET,
    fields={"pk": PK, "offset": {"type": "integer", "minimum": 0}},
    optional=("offset",),
    permission="view",
    read=True,
)
def history(inv):
    offset = inv.params.get("offset", 0)
    entries = timeline.build(inv.obj)
    rows = [
        {
            "kind": e.kind,
            "at": e.at,
            "author": e.actor,
            "text": scrub_sign_in_links(e.message.body_text if e.message else e.text),
            "attachments": e.attachments,
        }
        for e in entries[offset : offset + 25]
    ]
    inv.ctx.count_rows(len(rows))
    return Plan({"entries": rows, "next_offset": offset + 25 if offset + 25 < len(entries) else None})


@register_operation(
    "helpdesk.note",
    "Add an internal note to a ticket.",
    TICKET,
    fields={"pk": PK, "body": TEXT},
    routes=("helpdesk_ticket_note",),
)
def note(inv):
    body = inv.params["body"].replace("\r\n", "\n").strip()
    error = views.note_error(inv.obj, body)
    if error:
        raise ToolError(error)

    def commit():
        tickets.add_note(inv.obj, actor=inv.ctx.user, body=body)
        return {"added": True}

    return Plan({"ticket": inv.obj.display_number, "internal_only": True}, commit)


@register_operation(
    "helpdesk.reply",
    "Queue a real email reply to the requester.",
    TICKET,
    fields={
        "pk": PK,
        "body": TEXT,
        "cc": {"type": "string"},
        "status": {"enum": [v for v, _ in views.REPLY_STATUS_CHOICES]},
    },
    optional=("cc", "status"),
    routes=("helpdesk_ticket_reply",),
    opt_ins=DELIVERY,
)
def reply(inv):
    refusal = outbound.can_reply(inv.obj, views.HelpdeskSettings.load())
    if refusal:
        raise ToolError(str(refusal))
    try:
        replies._text(inv.params["body"])
        cc = replies.parse_cc(inv.params.get("cc", ""), inv.obj)
    except outbound.ReplyRefused as exc:
        raise ToolError(str(exc)) from exc
    seen = timezone.now()
    original = outbound.last_inbound(inv.obj)
    inv.ctx.bind_rows([original] if original else [], cc=cc)

    def commit():
        try:
            message = outbound.queue_reply(
                inv.obj,
                actor=inv.ctx.user,
                body=inv.params["body"],
                cc=inv.params.get("cc", ""),
                status=inv.params.get("status", ""),
                seen_at=parse_datetime(inv.ctx.approved_preview["reviewed_at"]),
            )
        except (outbound.ReplyCollision, outbound.ReplyRefused) as exc:
            raise ToolError(str(exc)) from exc
        return {"queued": str(message.pk)}

    return Plan(
        {
            "ticket": inv.obj.display_number,
            "recipient": inv.obj.requester_email,
            "cc": cc,
            "reviewed_at": seen.isoformat(),
        },
        commit,
    )


@register_operation(
    "helpdesk.resolve",
    "Resolve open tickets with a resolution code.",
    TICKET,
    fields={
        "pks": PKS,
        "resolution": {"enum": [c for c, _ in views.Ticket.ResolutionCode.choices]},
        "notes": {"type": "string"},
    },
    optional=("notes",),
    actions=("resolve_tickets",),
)
def resolve(inv):
    pks, qs = selected_rows(inv.ma, inv.request, inv.params["pks"])
    inv.request.POST.update({"apply": "1", "code": inv.params["resolution"], "notes": inv.params.get("notes", "")})
    form = ResolveForm(inv.request.POST)
    if not form.is_valid():
        raise ToolError(str(form.errors.get_json_data()))
    inv.ctx.bind_rows(qs)

    def commit():
        inv.ma.resolve_tickets(inv.request, qs)
        return messages(inv.request)

    return Plan({"pks": pks, "resolution": form.cleaned_data["code"]}, commit)


@register_operation(
    "helpdesk.intake",
    "Manage the helpdesk mailbox scan and checkpoint.",
    "helpdesk.HelpdeskSettings",
    fields={
        "action": {"enum": ["scan", "pause", "resume", "rescan", "lookback"]},
        "since": TEXT,
        "lookback_hours": {"type": ["integer", "null"]},
    },
    optional=("since", "lookback_hours"),
    routes=("helpdesk_intake",),
    opt_ins=DELIVERY,
)
def intake(inv):
    reader, mailbox, problem = controls.active_reader()
    action = inv.params["action"]
    if not mailbox or (reader is None and action in ("scan", "rescan")):
        raise ToolError(problem or "No intake mailbox is configured.")
    for k, v in inv.params.items():
        inv.request.POST[k] = str(v) if v is not None else ""
    cls = {"rescan": controls.RescanForm, "lookback": controls.LookbackForm}.get(action)
    if cls:
        form = cls(inv.request.POST)
        if not form.is_valid():
            raise ToolError(str(form.errors.get_json_data()))
    inv.ctx.bind_rows(inv.ma.get_queryset(inv.request), mailbox=mailbox)

    def commit():
        controls.apply_intake_control(inv.request, reader, mailbox, problem)
        return messages(inv.request)

    return Plan({"mailbox": mailbox, "action": action}, commit)
