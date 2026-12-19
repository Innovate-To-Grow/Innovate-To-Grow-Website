"""What the owner may do with a model, as the ModelAdmin answers it, and whether MCP lets writes through at all."""

from ..bridge.exposure import is_exposed


def admin_permissions(model, model_admin, request) -> dict:
    """``view/add/change/delete`` from the admin's own hooks plus ``can_write`` (the MCP write rules).

    Writes over MCP need both: the admin's permission and ``can_write``. A model the shared denylist keeps
    read-only (sign-in contacts, background jobs) answers ``can_write: false`` whatever the admin allows.
    """
    return {
        "view": bool(model_admin.has_view_or_change_permission(request)),
        "add": bool(model_admin.has_add_permission(request)),
        "change": bool(model_admin.has_change_permission(request)),
        "delete": bool(model_admin.has_delete_permission(request)),
        "can_write": is_exposed(model, write=True),
    }
