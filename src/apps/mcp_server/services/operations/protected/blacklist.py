"""Revoke and restore by database row id. A token value or JTI is never an input or result."""

from django.apps import apps

from ...tools.admin.bridge.lookup import load_object
from ...tools.core.admin_request import model_admin_for, require_permission
from ..adapters.forms import form_plan
from ..framework.registry import PK, register_operation

BLOCK = "token_blacklist.BlacklistedToken"
OUTSTANDING = "token_blacklist.OutstandingToken"


@register_operation(
    BLOCK + ".add",
    "Revoke an outstanding sign-in token by row id.",
    BLOCK,
    permission="add",
    fields={"outstanding_id": PK},
)
@register_operation(
    BLOCK + ".change",
    "Move a revocation to another token. This may restore a prior session.",
    BLOCK,
    fields={"pk": PK, "outstanding_id": PK},
)
def revoke(inv):
    ma = model_admin_for(apps.get_model(OUTSTANDING))
    require_permission(ma, inv.request, "view")
    row = load_object(ma, inv.request, inv.params["outstanding_id"])
    inv.ctx.bind_rows([row])
    plan = form_plan(inv, {"token": str(row.pk)}, allow=("token",))
    plan.preview.update(outstanding_id=str(row.pk), user_id=str(row.user_id), expires_at=row.expires_at)
    return plan
