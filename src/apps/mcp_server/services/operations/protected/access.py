"""Read and update existing per-form grants through the Admin's grant planner."""

from functools import partial

from apps.dynamic_forms.admin.form_views import access_plan as grants

from ...tools.core import ToolError
from ..framework.registry import PK, Plan, register_operation
from .designs import FORM, PREFIX, grant

CAPABILITIES = {"type": "array", "items": {"enum": list(grants.CAPABILITIES)}, "uniqueItems": True}
GRANT = {"member_id": PK, "capabilities": CAPABILITIES}


@register_operation(
    "forms.grants",
    "Inspect grants on a form you manage.",
    FORM,
    permission="view",
    read=True,
    fields={"pk": PK},
    routes=(PREFIX + "access",),
    authorize=partial(grant, "manage_access"),
)
def read_grants(inv):
    current = grants.current_grants(inv.obj)
    inv.ctx.count_rows(len(current))
    return Plan({"grants": [{"member_id": str(g.member_id), "capabilities": g.capabilities} for g in current]})


@register_operation(
    "forms.access",
    "Update a member and optionally other current grants together. An empty capability list revokes a grant.",
    FORM,
    permission="view",
    fields={
        "pk": PK,
        **GRANT,
        "other_grants": {
            "type": "array",
            "maxItems": 100,
            "items": {
                "type": "object",
                "properties": GRANT,
                "additionalProperties": False,
                "required": list(GRANT),
            },
        },
    },
    optional=("other_grants",),
    routes=(PREFIX + "access",),
    authorize=partial(grant, "manage_access"),
)
def access(inv):
    current = grants.current_grants(inv.obj)
    member_id = inv.params["member_id"]
    existing = {str(g.member_id) for g in current}
    replacements = {}
    for item in inv.params.get("other_grants", []):
        other = item["member_id"]
        if other not in existing or other == member_id or other in replacements:
            raise ToolError("Specify each existing grant only once in other_grants.")
        replacements[other] = item["capabilities"]
    new_id = ""
    if member_id in existing:
        replacements[member_id] = inv.params["capabilities"]
    else:
        new_id = member_id
    changes, member, caps, errors = grants.plan_grants(
        current, grants.candidates(inv.obj), replacements, new_id=new_id, capabilities=inv.params["capabilities"]
    )
    if errors:
        raise ToolError(" ".join(errors))
    inv.ctx.bind_rows(current)

    def commit():
        return {"changed": grants.apply_grants(inv.ctx.user, inv.obj, changes, member, caps)}

    return Plan({"form": str(inv.obj), **inv.params}, commit)
