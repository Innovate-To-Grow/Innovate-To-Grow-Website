"""``run_admin_action``: an admin changelist action on selected records, previewed and approved in I2G Admin first.

The action runs with the request the changelist would send (``action``, ``_selected_action``, ``post=yes``) so
actions that read the POST behave as in the browser. Selected rows and their inline children are snapshotted
before and after, but an action may do more than change those rows (send mail, queue jobs, write elsewhere), so the
call is marked partly reversible with a note saying so.

The tool is open at *Read and edit* for the actions in ``WRITE_LEVEL_ACTIONS`` only (D-5); every other action asks
for full access and an Admin's approval of the exact call (``ctx.require_approval``), as every action did before.
"""

from apps.core.services.db_tools.safe_orm import record_repr

from ....limits.recipients import resume_preview, resume_refusal
from ...core import WRITE, Tool, ToolError, register
from ...core.admin_request import build_admin_request, collected_messages, require_permission
from ...members import admin_accounts
from ..bridge.exposure import split_actions
from ..bridge.guard import guarded, list_arg, text_arg
from ..bridge.lookup import MODEL_PARAM, open_admin
from ..bridge.members import action_review, record_details
from ..catalog.admin_parts import action_description
from . import snapshot
from .action_response import created_rows, created_summary, interpret

MAX_PKS = 100
SIDE_EFFECT_NOTE = (
    "Admin actions may have effects outside the database (emails, exports, jobs) that a rollback does not undo."
)
# D-5: actions that only add or publish inside this site, each undone at the same level (archive the duplicated draft,
# unpublish the semester), so they run at 'Read and edit' without an approval, like the create_record and
# update_record calls they match. Nothing they do leaves the system.
WRITE_LEVEL_ACTIONS = frozenset(
    {("mail.emailcampaign", "duplicate_campaigns_action"), ("projects.semester", "publish_selected")}
)
APPROVAL_REASON = "Runs an I2G Admin action on the listed records; it may change them all at once or send mail."


def needs_approval(model, name: str) -> bool:
    """Whether running ``name`` on ``model`` needs full access and an Admin's approval (every action but D-5's)."""
    return (model._meta.label_lower, name) not in WRITE_LEVEL_ACTIONS


def _prepare(ctx, arguments: dict):
    model, model_admin, request = open_admin(ctx, arguments, write=True)
    require_permission(model_admin, request, "view")
    name = text_arg(arguments, "action")
    if name == "delete_selected":
        raise ToolError("Use delete_record to delete records (it previews everything that goes).")
    available, withheld = split_actions(model_admin, request)
    if name in withheld:
        # Refused here, before an approval is requested: the reason says what to use or where to go instead.
        raise ToolError(f"No admin action '{name}' on {model._meta.label} for you: {withheld[name][1]}")
    if name not in available:
        names = ", ".join(sorted(key for key in available if key != "delete_selected")) or "none"
        raise ToolError(f"No admin action '{name}' on {model._meta.label} for you. Available: {names}.")
    pks = _pks(model, list_arg(arguments, "pks"))
    queryset = model_admin.get_queryset(request).filter(pk__in=pks)
    found = {str(pk) for pk in queryset.values_list("pk", flat=True)}
    missing = [pk for pk in pks if pk not in found]
    if missing:
        raise ToolError(f"No {model._meta.verbose_name} with pk {', '.join(missing)} (or you cannot see it).")
    admin_accounts.refuse_action(model, name, pks)
    if reason := resume_refusal(model, name, pks):
        raise ToolError(reason)
    return model, model_admin, available[name], pks, queryset


def _pks(model, values) -> list[str]:
    if not values or len(values) > MAX_PKS or not all(isinstance(v, str | int) for v in values):
        raise ToolError(f"'pks' must list 1 to {MAX_PKS} record pks.")
    pk_field = model._meta.pk
    return list(dict.fromkeys(str(pk_field.to_python(value)) for value in values))


@guarded
def preview_action(ctx, arguments: dict) -> dict:
    model, _admin, (_func, name, description), pks, queryset = _prepare(ctx, arguments)
    selected = list(queryset)
    return {
        "action": name,
        "description": action_description(model, description),
        "model": model._meta.label,
        "records": [{"pk": str(obj.pk), "repr": record_repr(obj), **record_details(model, obj)} for obj in selected],
        "note": SIDE_EFFECT_NOTE,
        **action_review(model, name, selected),
        **resume_preview(model, name, pks),
    }


@guarded
def run_admin_action(ctx, arguments: dict) -> dict:
    model, model_admin, (func, name, _description), pks, queryset = _prepare(ctx, arguments)
    if needs_approval(model, name):
        ctx.require_approval([APPROVAL_REASON], preview_action(ctx, arguments))
    selected = list(queryset)
    data = {"action": name, "_selected_action": pks, "post": "yes", "index": "0"}
    request = build_admin_request(ctx, data=data)
    children = snapshot.inline_models(model_admin, request)
    pending = snapshot.begin(ctx, "action", model, snapshot.with_children(selected, children), object_repr=name)
    with created_rows() as rows:
        note = interpret(func(model_admin, request, model_admin.get_queryset(request).filter(pk__in=pks)))
    snapshot.finish(ctx, pending, snapshot.fresh_rows(selected, children))
    ctx.mark_partial()
    ctx.note_side_effect(SIDE_EFFECT_NOTE)
    result = {"action": name, "affected": len(selected), "messages": collected_messages(request)}
    created, total = created_summary(model, rows)
    if created:
        # The ids of what the action made (a copied campaign), so the AI can read or change it next.
        result["created"] = created
        if total > len(created):
            result["created_total"] = total
    if note:
        result["note"] = note
    return result


RUN_ADMIN_ACTION = Tool(
    name="run_admin_action",
    title="Run an admin action",
    description=(
        "Run one of a model's I2G Admin actions (describe_model lists them) on selected records, as the changelist "
        "does; the result lists the rows the action created (created). Actions that need their own page or only "
        "download a file are not offered: describe_model's unavailable_actions says why. Resuming paused recipients "
        "queues at most the recipient_limit get_campaign_status reports; resume more in I2G Admin. Two actions run at "
        "'Read and edit' without an approval: duplicate_campaigns_action on mail.EmailCampaign and publish_selected "
        "on projects.Semester. Every other action needs full access, and its first call changes nothing: it returns "
        "status 'approval_required' with a preview and an approval_url; once an Admin has approved it in I2G Admin, "
        "call again with exactly the same arguments."
    ),
    handler=run_admin_action,
    input_schema={
        "properties": {
            "model": MODEL_PARAM,
            "action": {"type": "string", "description": "The action name from describe_model."},
            "pks": {
                "type": "array",
                "items": {"type": "string"},
                "minItems": 1,
                "maxItems": MAX_PKS,
                "description": "The pks of the records to run it on.",
            },
        },
        "required": ["model", "action", "pks"],
    },
    access=WRITE,
    side_effects="Admin actions may send emails, queue jobs or write outside the database.",
)

register(RUN_ADMIN_ACTION)
