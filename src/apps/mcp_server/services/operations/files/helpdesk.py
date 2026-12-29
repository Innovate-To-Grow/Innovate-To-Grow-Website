"""Admin-authorized reads of Helpdesk attachments."""

from base64 import b64encode
from uuid import UUID

from django.template.response import TemplateResponse
from django.urls import reverse

from apps.helpdesk.admin.tickets.views import attachment_view

from ...tools.core import ToolError
from ..framework.registry import FLAG, PK, Plan, register_operation

TICKET = "helpdesk.Ticket"
ATTACHMENT_CHUNK_BYTES = 30_000


@register_operation(
    "helpdesk.attachment",
    "Read a ticket attachment in chunks. For archives, review the warning before acknowledging it.",
    TICKET,
    fields={
        "pk": PK,
        "attachment_id": PK,
        "offset": {"type": "integer", "minimum": 0},
        "acknowledge_archive": FLAG,
    },
    optional=("offset", "acknowledge_archive"),
    permission="view",
    read=True,
    routes=("helpdesk_ticket_attachment",),
)
def attachment(inv):
    try:
        attachment_id = UUID(inv.params["attachment_id"])
    except ValueError as exc:
        raise ToolError("Attachment ID must be a UUID.") from exc
    inv.request.path = reverse("admin:helpdesk_ticket_attachment", args=[inv.obj.pk, attachment_id])
    if inv.params.get("acknowledge_archive"):
        inv.request.GET["confirm"] = "1"
    response = attachment_view(inv.request, inv.obj.pk, attachment_id)
    if isinstance(response, TemplateResponse):
        return Plan({"archive_warning": "An archive cannot be inspected before delivery. Review before downloading."})

    offset = inv.params.get("offset", 0)
    content = response.content
    if offset > len(content):
        raise ToolError("The offset is past the end of the attachment.")
    end = min(offset + ATTACHMENT_CHUNK_BYTES, len(content))
    inv.ctx.count_rows(1)
    return Plan(
        {
            "content_type": response.headers["Content-Type"],
            "content_disposition": response.headers["Content-Disposition"],
            "offset": offset,
            "size": len(content),
            "next_offset": end if end < len(content) else None,
            "content_base64": b64encode(content[offset:end]).decode("ascii"),
        }
    )
