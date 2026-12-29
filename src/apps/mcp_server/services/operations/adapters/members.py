"""Member access, the primary-address switch, phone cleanup and event templates."""

from django.utils import timezone

from apps.authn.admin.members.contact.normalization import apply_phone_changes, compute_phone_changes
from apps.authn.services.contacts.primary_switch import (
    StaleSwitch,
    SwitchRefused,
    fingerprint,
    member_emails,
    switch_primary_email,
)
from apps.event.models import Event, EventRegistration
from apps.mcp_server.models import McpApproval

from ...tools.admin.bridge.lookup import load_object
from ...tools.admin.bridge.members import member_details
from ...tools.admin.related.formsets import INLINE_PARAM, edits
from ...tools.core import ToolError
from ...tools.core.admin_request import model_admin_for, require_permission
from ...tools.core.approvals import APPROVER_NOTE
from ...tools.members.lookup import admin_role
from ..framework.registry import FLAG, PK, Plan, register_operation
from .forms import form_plan

CONTACTS = {
    "authn.ContactEmail": ("email_address", "email_type", "subscribe", "verified"),
    "authn.ContactPhone": ("phone_number", "region", "subscribe", "verified"),
}


def _with_receipt(ctx, result):
    if not ctx.approved_preview.get("finish_in_admin"):
        receipt = {key: result[key] for key in ("pk", "admin_role") if key in result}
        McpApproval.objects.filter(pk=ctx.approval_id, execution_call=ctx.call).update(
            preview={**ctx.approved_preview, "receipt": receipt},
            updated_at=timezone.now(),
        )
    return result


@register_operation(
    "member.add_with_contacts",
    "Create a member with sign-in contacts in the same reviewed form.",
    "authn.Member",
    permission="add",
    fields={"values": {"type": "object"}, "inlines": INLINE_PARAM},
)
@register_operation(
    "member.contacts",
    "Save a member and their contact rows in one reviewed form.",
    "authn.Member",
    fields={"pk": PK, "values": {"type": "object"}, "inlines": INLINE_PARAM},
    optional=("values",),
)
def contacts(inv):
    if inv.obj:
        inv.ctx.bind_rows([*inv.obj.contact_emails.all(), *inv.obj.contact_phones.all()])
    plan = form_plan(inv, inv.params.get("values", {}), inlines=edits(inv.params), reviewed=CONTACTS)
    preview = {**plan.preview, "contact_changes": inv.params["inlines"]}
    return Plan(preview, lambda: _with_receipt(inv.ctx, plan.commit()))


@register_operation(
    "member.access",
    "Grant or remove Admin access. Demotion revokes the member's grants.",
    "authn.Member",
    fields={"pk": PK, "admin": FLAG},
)
def access(inv):
    # Contact methods identify the account gaining access. A new sign-in address needs fresh review too.
    member = inv.obj
    grant = inv.params["admin"]
    if grant and not member.is_active:
        raise ToolError("Activate this member before requesting Admin access.")
    inv.ctx.bind_rows([*member.contact_emails.all(), *member.contact_phones.all()])
    details = member_details(member)
    current = "an Admin" if admin_role(member) == "admin" else "a member without Admin access"
    target = f"{details['name'] or 'No name'} ({details['email'] or 'no primary email'})"
    effect = (
        "This gives the member full access to I2G Admin."
        if grant
        else "Removing access also ends this member's MCP connections."
    )
    note = f"{target} is currently {current}. {effect}"
    plan = form_plan(inv, {"is_staff": grant}, allow={"is_staff"})
    # A form diff or the absence of a confirmation could disclose the current staff flag.
    review = {
        "pk": str(member.pk),
        "request": "Grant Admin access" if grant else "Remove Admin access",
        APPROVER_NOTE: note,
    }

    def commit():
        saved = plan.commit()
        member.refresh_from_db(fields=["is_active", "is_staff"])
        role = admin_role(member)
        if (role == "admin") != grant:
            raise ToolError("The saved member did not reach the requested role. Check the account in I2G Admin.")
        return _with_receipt(inv.ctx, {"pk": saved["pk"], "admin_role": role})

    return Plan(review, commit)


@register_operation(
    "member.switch_primary",
    "Switch to a verified email. This changes how the member signs in.",
    "authn.Member",
    fields={"pk": PK, "contact_id": PK},
    routes=("authn_member_switch_primary_email",),
)
def primary(inv):
    emails = list(member_emails(inv.obj))
    target = next((row for row in emails if str(row.pk) == inv.params["contact_id"]), None)
    if not target or not target.verified or target.email_type == "primary":
        raise ToolError("Choose a verified, non-primary email belonging to this member.")
    require_permission(model_admin_for(type(target)), inv.request, "change", target)
    seen = fingerprint(inv.obj, emails)
    inv.ctx.bind_state(seen)

    def commit():
        try:
            switch_primary_email(
                member=inv.obj,
                contact_email_id=target.pk,
                actor=inv.ctx.user,
                seen=seen,
                via="Switch primary email via MCP",
            )
        except (SwitchRefused, StaleSwitch) as exc:
            raise ToolError(str(exc)) from exc
        return {"primary_email": target.email_address}

    return Plan({"member": str(inv.obj), "new_primary": target.email_address}, commit)


@register_operation(
    "member.normalize_phones",
    "Normalize all contact and attendee phones, deleting duplicates.",
    "authn.ContactPhone",
    actions=("normalize_all_phones",),
    routes=("authn_contactphone_normalize_preview", "authn_contactphone_normalize_apply"),
)
def normalize(inv):
    phones, registrations = compute_phone_changes()
    affected = [row for row in phones if row["changed"] or row["is_duplicate"]]
    for row in affected:
        load_object(inv.ma, inv.request, row["pk"], permission="delete" if row["is_duplicate"] else "change")
    for row in registrations:
        load_object(model_admin_for(EventRegistration), inv.request, row["pk"], permission="change")
    inv.ctx.bind_state([phones, registrations])

    def commit():
        updated, duplicates, regs = apply_phone_changes(phones, registrations)
        return {"normalized": updated, "duplicates_deleted": duplicates, "registrations": regs}

    return Plan(
        {
            "contacts": len(affected),
            "duplicates": sum(r["is_duplicate"] for r in affected),
            "registrations": len(registrations),
        },
        commit,
    )


@register_operation(
    "event.copy_template",
    "Prepare safe create_record arguments for copying an event.",
    "event.Event",
    permission="view",
    fields={"pk": PK},
    read=True,
)
def event_copy(inv):
    from apps.event.services.registration.event_copy import build_event_copy_template

    from ...tools.admin.bridge.form_only import is_settable

    require_permission(inv.ma, inv.request, "add")
    template = build_event_copy_template(inv.obj)
    form = inv.ma.get_form(inv.request)
    values = {
        name: value
        for name, value in template.event_initial.items()
        if name in form.base_fields and is_settable(Event, name)
    }
    arguments = {"model": "event.Event", "values": values}
    children = {}
    inlines = {inline.model._meta.label: inline for inline in inv.ma.get_inline_instances(inv.request, inv.obj)}
    for label, rows in (("event.Ticket", template.ticket_initial()), ("event.Question", template.question_initial())):
        if rows and label in inlines and inlines[label].has_view_or_change_permission(inv.request, inv.obj):
            children[label] = [{"values": row} for row in rows]
    if children:
        arguments["inlines"] = children
    inv.ctx.count_rows(1 + sum(len(items) for items in children.values()))
    return Plan({"create_arguments": arguments, "next_step": "Set a new name, slug and dates, then use create_record."})
