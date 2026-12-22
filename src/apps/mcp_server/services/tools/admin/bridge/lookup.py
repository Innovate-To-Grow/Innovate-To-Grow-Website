"""Finding the model, its ModelAdmin and one record the way the admin's change page does.

``get_object`` is the admin's own hook: it applies the admin's ``get_queryset`` (an admin that hides some rows hides
them from MCP too) and returns ``None`` for a missing or malformed pk, which becomes a clear ``ToolError``.
"""

from ...core import ToolError
from ...core.admin_request import build_admin_request, require_permission
from .exposure import resolve_model
from .guard import text_arg

# The shared input-schema pieces every generic tool uses for the same argument.
MODEL_PARAM = {
    "type": "string",
    "description": 'The model as "app_label.ModelName" (any case), e.g. "projects.Semester". See list_models.',
}
PK_PARAM = {"type": "string", "description": "The record's primary key (the pk from search_records)."}


def open_admin(ctx, arguments: dict, *, write: bool = False, data=None, method: str = "POST"):
    """``(model, model_admin, request)`` for the ``model`` argument; the request acts as the connection's owner."""
    model, model_admin = resolve_model(arguments.get("model"), write=write)
    request = build_admin_request(ctx, method=method, data=data)
    return model, model_admin, request


def load_object(model_admin, request, pk, *, permission: str = "view"):
    """The record ``pk`` through the admin's ``get_object``, after the admin's own ``permission`` check on it."""
    if permission in {"change", "delete"}:
        # Admin querysets may aggregate or join nullable relations. Lock only the base table.
        model_admin.model._base_manager.select_for_update().filter(pk=pk).exists()
    obj = model_admin.get_object(request, str(pk))
    if obj is None:
        label = model_admin.model._meta.verbose_name
        raise ToolError(f"No {label} with pk '{pk}' (or you cannot see it). Find it with search_records.")
    require_permission(model_admin, request, permission, obj)
    return obj


def pk_arg(arguments: dict) -> str:
    return text_arg(arguments, "pk")
