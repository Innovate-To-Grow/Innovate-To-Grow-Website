"""Form adapters for protected resources. No generic ORM access or snapshots of these tables."""

import json

from django import forms

from ...tools.admin.bridge.form_data import current_data, form_errors, to_form_data
from ...tools.admin.bridge.form_only import is_settable
from ...tools.admin.catalog.form_fields import describe_form_field
from ...tools.admin.related.confirmation import confirmation, review_edits
from ...tools.admin.related.formsets import INLINE_PARAM, edits, validate_inlines
from ...tools.admin.writes import gates
from ...tools.admin.writes.save import blank_form, commit_form
from ...tools.core import ToolError
from ...tools.members import admin_accounts
from ...tools.sheets import write_syncs
from ..framework.dispatch import messages
from ..framework.registry import PK, VALUES, Plan, register_operation

# Only forms whose save hooks and security boundaries were reviewed. Credentials use an Admin continuation.
FORMS = {
    "authn.RSAKeypair": "ac",
    "authn.ContactEmail": "ac",
    "authn.ContactPhone": "ac",
    "authn.AdminInvitation": "a",
    "authn.MemberSheetSyncConfig": "ac",
    "projects.PastProjectsSheetConfig": "ac",
    "mail.SmsOptOut": "a",
    "mail.SmsConfig": "c",
    "helpdesk.HelpdeskSettings": "ac",
    "helpdesk.ResponseTemplate": "ac",
    "helpdesk.SLATarget": "ac",
    "helpdesk.Ticket": "c",
    "helpdesk.TicketCategory": "ac",
    "dynamic_forms.DynamicForm": "ac",
    "dynamic_forms.DynamicFormResponse": "c",
    "system_intelligence.SystemIntelligenceConfig": "ac",
}
AI_LIMITS = frozenset(
    {
        "public_assistant_max_response_tokens",
        "public_assistant_max_estimated_input_tokens",
        "public_assistant_ip_token_limit",
        "public_assistant_ip_token_window_seconds",
        "public_assistant_global_token_limit",
    }
)
SHEET_CONFIGS = ("authn.MemberSheetSyncConfig", "projects.PastProjectsSheetConfig")
SHEET = ("allow_sheet_sync",)
DELIVERY = ("allow_delivery",)


def editable(ma, request, obj, blank):
    readonly = ma.get_readonly_fields(request, obj)
    return {
        name: field
        for name, field in blank.fields.items()
        if name not in readonly
        and not field.disabled
        and not isinstance(field, forms.FileField)
        and (
            is_settable(ma.model, name)
            or (ma.model._meta.label == "system_intelligence.SystemIntelligenceConfig" and name in AI_LIMITS)
        )
    }


def describe_form(ma, request, obj):
    blank = blank_form(ma, request, obj)
    return [describe_form_field(name, field) for name, field in editable(ma, request, obj, blank).items()]


def _validate_form(form, values, preserve):
    if any(name not in form.fields or form.fields[name].disabled for name in values):
        raise ToolError("A submitted field is not editable in this admin form.")
    # Preserve installed credentials on the instance. No credential goes into the synthetic POST.
    for name in preserve:
        if name in form.fields:
            form.fields[name].disabled = True
    if not form.is_valid():
        errors = form_errors(form)
        for name in set(errors) & set(preserve):
            errors[name] = ["Check the saved credential in I2G Admin."]
        raise ToolError("I2G Admin refused the values: " + json.dumps(errors, ensure_ascii=False))


def form_plan(inv, values, *, extra=None, allow=(), inlines=None, reviewed=(), preserve=(), review=None):
    ma, request, obj = inv.ma, inv.request, inv.obj
    blank = blank_form(ma, request, obj)
    permitted = editable(ma, request, obj, blank)
    for name in values:
        if name not in permitted and not (name in allow and name in blank.fields and not blank.fields[name].disabled):
            raise ToolError(f"'{name}' is not editable on this admin form.")
    data = current_data(blank, skip=set(values) | set(preserve)) | to_form_data(blank.fields, values) | (extra or {})
    for name, value in data.items():
        request.POST.setlist(name, [str(v) for v in value] if isinstance(value, list) else [str(value)])
    change = obj is not None
    cls = ma.get_form(request, obj, change=change)
    before = gates.before_values(ma.model, obj)
    form = cls(request.POST, request.FILES, instance=obj)
    _validate_form(form, values, preserve)
    if change:
        admin_accounts.refuse_deactivation(ma.model, before, form.instance)
    written, formsets = validate_inlines(ma, request, form.instance, inlines, change, reviewed=reviewed)

    form_review = confirmation(ma, request, form, formsets, created=not change)
    if change:
        review_edits(inv.ctx, form, inv.params.get("values") or {})

    def commit():
        saved = commit_form(ma, request, form, formsets, change)
        write_syncs.note_write_syncs(inv.ctx, request, [saved, *written.report(request)])
        return {"pk": str(saved.pk), **messages(request)}

    return Plan(
        {
            "model": ma.model._meta.label,
            "pk": str(obj.pk) if change else None,
            "changed_fields": form.changed_data,
            **({"form_review": form_review} if form_review is not None else {}),
            **(review(form.instance) if review else {}),
        },
        commit,
    )


def _sheet_source(config):
    if config._meta.label == "authn.MemberSheetSyncConfig":
        summary = {"google_sheet_id": config.google_sheet_id, "worksheet_gid": config.worksheet_gid}
        if config.is_configured:
            summary["warning"] = "Queued and future member exports use this configured destination."
        return summary
    return {"sheet_id": config.sheet_id, "worksheet_name": config.worksheet_name}


def save(inv):
    extra = {}
    if "draft_revision" in inv.params:
        items = inv.params.get("items")
        if items is not None and not inv.ma.can_edit(inv.request, inv.obj):
            raise ToolError("This administrator cannot edit questions.")
        schema = inv.obj.draft_schema if items is None else {"items": items}
        extra = {"draft_revision": inv.params["draft_revision"], "draft_schema": json.dumps(schema)}
    review = _sheet_source if inv.ma.model._meta.label in SHEET_CONFIGS else None
    plan = form_plan(inv, inv.params["values"], extra=extra, review=review)
    if limits := AI_LIMITS.intersection(inv.params["values"]):
        plan.preview["usage_limits"] = {key: inv.params["values"][key] for key in sorted(limits)}
    return plan


def register_forms():
    for label, modes in FORMS.items():
        opts = SHEET if label in SHEET_CONFIGS else DELIVERY if label == "authn.AdminInvitation" else ()
        for mode in modes:
            verb = "add" if mode == "a" else "change"
            fields = {"values": VALUES} if mode == "a" else {"pk": PK, "values": VALUES}
            if (label, mode) == ("dynamic_forms.DynamicForm", "c"):
                fields.update(draft_revision={"type": "integer"}, items={"type": "array"}, values={"type": "object"})
            register_operation(
                f"{label}.{verb}",
                f"{verb.title()} {label} through its admin form.",
                label,
                permission=verb,
                fields=fields,
                optional=("items",),
                opt_ins=opts,
            )(save)


register_forms()


@register_operation(
    "schedule.add",
    "Create a schedule together with its Google Sheets source and agenda.",
    "event.CurrentProjectSchedule",
    permission="add",
    fields={"values": VALUES, "inlines": INLINE_PARAM},
    optional=("inlines",),
    opt_ins=SHEET,
)
@register_operation(
    "schedule.source",
    "Change the schedule's Google Sheet source.",
    "event.CurrentProjectSchedule",
    fields={"pk": PK, "values": VALUES},
    opt_ins=SHEET,
)
def source(inv):
    from ...tools.admin.bridge.exposure import SOURCE_FIELDS

    values = inv.params["values"]
    if inv.obj is None:
        return form_plan(inv, values, allow=SOURCE_FIELDS["event.currentprojectschedule"], inlines=edits(inv.params))
    if set(values) - SOURCE_FIELDS["event.currentprojectschedule"]:
        raise ToolError("Only sheet_id, tracks_gid and projects_gid are accepted.")
    return form_plan(inv, values, allow=SOURCE_FIELDS["event.currentprojectschedule"])
