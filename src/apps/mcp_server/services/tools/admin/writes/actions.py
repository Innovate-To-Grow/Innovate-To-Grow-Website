"""``run_admin_action``: an admin changelist action on selected records, previewed and approved in I2G Admin first.

The action runs with the request the changelist would send (``action``, ``_selected_action``, ``post=yes``) so
actions that read the POST behave as in the browser. Selected rows and their inline children are snapshotted
before and after, but an action may do more than change those rows (send mail, queue jobs, write elsewhere), so the
call is marked partly reversible with a note saying so.
"""

from apps.core.services.db_tools.safe_orm import record_repr

from ...core import APPROVAL_NOTE, FULL, Tool, ToolError, register
from ...core.admin_request import build_admin_request, collected_messages, require_permission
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
    }


@guarded
def run_admin_action(ctx, arguments: dict) -> dict:
    model, model_admin, (func, name, _description), pks, queryset = _prepare(ctx, arguments)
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
        "download a file are not offered: describe_model's unavailable_actions says why." + APPROVAL_NOTE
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
    access=FULL,
    side_effects="Admin actions may send emails, queue jobs or write outside the database.",
    approval_reason="Runs an I2G Admin action on the listed records; it may change them all at once or send mail.",
)

register(RUN_ADMIN_ACTION)
