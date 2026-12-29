"""``run_admin_action``: an admin changelist action on selected records, using the changelist permissions.

The action runs with the request the changelist would send (``action``, ``_selected_action``, ``post=yes``) so
actions that read the POST behave as in the browser. Selected rows and their inline children are snapshotted
before and after, but an action may do more than change those rows (send mail, queue jobs, write elsewhere), so the
call is marked partly reversible with a note saying so.
"""

from apps.core.services.db_tools.safe_orm import record_repr

from ...core import APPROVAL_NOTE, WRITE, Tool, ToolError, register
from ...core.admin_request import require_permission
from ...members import admin_accounts
from ..bridge.exposure import split_actions
from ..bridge.guard import guarded, list_arg, text_arg
from ..bridge.lookup import MODEL_PARAM, open_admin
from ..bridge.members import action_review, record_details
from ..catalog.admin_parts import action_description
from ..related.impact import bind_impact
from ..related.selection import MAX_PKS, action_messages, deletion, selected_rows
from . import snapshot
from .action_response import created_rows, created_summary, interpret

APPROVAL_REASON = "Runs an I2G Admin action on the listed records; it may change them all at once or send mail."


def needs_approval(model, name: str) -> bool:
    """Draft duplication is a plain write. Publishing to the public site always needs review."""
    return (model._meta.label_lower, name) != ("mail.emailcampaign", "duplicate_campaigns_action")


SIDE_EFFECT_NOTE = (
    "Admin actions may have effects outside the database (emails, exports, jobs) that a rollback does not undo."
)


def _prepare(ctx, arguments: dict):
    name = text_arg(arguments, "action")
    data = {"action": name, "_selected_action": list_arg(arguments, "pks"), "post": "yes", "index": "0"}
    model, model_admin, request = open_admin(ctx, arguments, write=True, data=data)
    require_permission(model_admin, request, "view")
    available, withheld = split_actions(model_admin, request)
    if name in withheld:
        # Refused here, before an approval is requested: the reason says what to use or where to go instead.
        raise ToolError(f"No admin action '{name}' on {model._meta.label} for you: {withheld[name][1]}")
    if name not in available:
        names = ", ".join(sorted(key for key in available if key != "delete_selected")) or "none"
        raise ToolError(f"No admin action '{name}' on {model._meta.label} for you. Available: {names}.")
    permission = {"delete_selected": "delete", "restore_revision": "view", "duplicate_campaigns_action": "add"}.get(
        name, "change"
    )
    _, queryset = selected_rows(model_admin, request, list_arg(arguments, "pks"), permission=permission)
    selected = list(queryset)
    removal = name in admin_accounts.REMOVAL_ACTIONS and admin_accounts.check_removal(
        model, request, selected, action=admin_accounts.REMOVAL_ACTIONS[name]
    )
    if name == "delete_selected":
        rows, counts = deletion(model_admin, request, selected)
    else:
        rows, counts = snapshot.with_children(selected, snapshot.inline_models(model_admin, request)), {}
    impact = bind_impact(ctx, name, queryset, rows)
    return model, model_admin, request, available[name], queryset, rows, counts, impact, removal


@guarded
def preview_action(ctx, arguments: dict) -> dict:
    return _preview(_prepare(ctx, arguments))


def _preview(prepared):
    model, _admin, _request, (_func, name, description), queryset, _rows, counts, impact, removal = prepared
    selected = list(queryset)
    return {
        "action": name,
        "description": action_description(model, description),
        "model": model._meta.label,
        "records": [{"pk": str(obj.pk), "repr": record_repr(obj), **record_details(model, obj)} for obj in selected],
        "note": SIDE_EFFECT_NOTE,
        **({"model_count": counts} if counts else {}),
        **({"impact": impact} if impact else {}),
        **action_review(model, name, selected),
        **(admin_accounts.deletion_review() if removal and name == "delete_selected" else {}),
        **({"paused_recipients": impact["paused_recipients"]} if "paused_recipients" in impact else {}),
    }


@guarded
def run_admin_action(ctx, arguments: dict) -> dict:
    prepared = _prepare(ctx, arguments)
    model, model_admin, request, (func, name, _description), queryset, before, _counts, _impact, removal = prepared
    if needs_approval(model, name):
        ctx.require_approval([APPROVAL_REASON], _preview(prepared))
    selected = list(queryset)
    children = snapshot.inline_models(model_admin, request)
    pending = snapshot.begin(ctx, "action", model, before, object_repr=name)
    with created_rows() as rows:
        note = interpret(func(model_admin, request, queryset))
    feedback = action_messages(request, name)
    snapshot.finish(ctx, pending, snapshot.fresh_rows(selected, children))
    ctx.mark_partial()
    ctx.note_side_effect(SIDE_EFFECT_NOTE)
    if removal:
        ctx.note_side_effect(admin_accounts.REMOVAL_EFFECT)
    result = {"action": name, "affected": len(selected), **feedback}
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
        "download a file are listed under unavailable_actions. A resume queues the reviewed paused recipients. "
        "Only campaign draft duplication runs immediately. "
        "All other actions need full access." + APPROVAL_NOTE
    ),
    handler=run_admin_action,
    preview=preview_action,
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


@guarded
def standalone_preview(ctx, arguments):
    from ...core.approvals import for_client

    preview = preview_action(ctx, arguments)
    ctx.count_rows(len(preview["records"]))
    return for_client(preview)


register(
    RUN_ADMIN_ACTION,
    Tool(
        name="preview_admin_action",
        title="Preview an admin action",
        description="Check the selected objects, action permissions and deletion impact. Does not request approval.",
        input_schema=RUN_ADMIN_ACTION.input_schema,
        handler=standalone_preview,
    ),
)
