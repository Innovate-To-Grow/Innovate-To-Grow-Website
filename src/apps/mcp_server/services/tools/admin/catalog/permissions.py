"""What the owner may do with a model, as the ModelAdmin answers it, and whether MCP lets writes through at all."""

from ...core import FULL, WRITE
from ..bridge.exposure import is_exposed


def admin_permissions(model, model_admin, request, obj=None) -> dict:
    """``view/add/change/delete`` from the admin's own hooks plus ``can_write`` (the MCP write rules).

    Writes over MCP need both: the admin's permission and ``can_write``. A model the shared denylist keeps
    read-only (sign-in contacts, background jobs) answers ``can_write: false`` whatever the admin allows.
    """
    return {
        "view": bool(model_admin.has_view_or_change_permission(request, obj)),
        "add": bool(model_admin.has_add_permission(request)),
        "change": bool(model_admin.has_change_permission(request, obj)),
        "delete": bool(model_admin.has_delete_permission(request, obj)),
        "can_write": is_exposed(model, write=True),
    }


def generic_inlines(ma, request):
    """A read-only display of children is not a write path."""
    from ..bridge.exposure import is_writable_target
    from ..related.formsets import inline_permissions

    return any(
        is_writable_target(inline.model) and any(inline_permissions(inline, cls, request, None).values())
        for cls, inline in ma.get_formsets_with_inlines(request)
    )


def effective(permissions, connection, *, inline_writes):
    """Generic operations permitted by both Admin and this grant. High-impact edits also require full access."""
    write = permissions["can_write"] and connection.allows(WRITE)
    full = write and connection.allows(FULL)
    return {
        "view": permissions["view"],
        "add": write and permissions["add"],
        "change": write and permissions["change"],
        "delete": full and permissions["delete"],
        "inline_writes": write and inline_writes and (permissions["change"] or permissions["add"]),
    }
