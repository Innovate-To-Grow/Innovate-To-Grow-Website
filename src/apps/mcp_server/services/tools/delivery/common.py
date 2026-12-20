"""Object access and version checks shared by outbound operations."""

from uuid import UUID

from django.utils.crypto import constant_time_compare, salted_hmac

from apps.core.services.background_jobs import jobs_enabled

from ..core import ToolError
from ..core.admin_request import build_admin_request, model_admin_for, require_permission
from ..core.approvals import arguments_hash

REVISION = {"type": "string", "description": "Copy the current revision from the status result."}
IDENTIFIER = {"type": "string", "format": "uuid"}


def inputs(**fields):
    return {"properties": fields, "required": list(fields)}


def target(ctx, arguments, model, key, *, write=False, extra=()):
    """Lock the base row before the admin lookup. Some admin querysets join nullable relations."""
    check_fields(arguments, {key, *extra})
    try:
        pk = UUID(str(arguments[key]))
    except ValueError as exc:
        raise ToolError(f"Supply a valid {key} UUID.") from exc

    request = build_admin_request(ctx, method="POST" if write else "GET")
    model_admin = model_admin_for(model)
    if write:
        require_jobs()
        require_permission(model_admin, request, "change")
        if not model.objects.select_for_update().filter(pk=pk).exists():
            raise ToolError("Record not found or unavailable.")
    obj = model_admin.get_object(request, str(pk))
    if obj is None:
        raise ToolError("Record not found or unavailable.")
    require_permission(model_admin, request, "view", obj)
    if write:
        require_permission(model_admin, request, "change", obj)
    return obj, model_admin, request


def require_change(ctx, model, pk):
    """Refuse before an approval is requested when the owner could not make the change once it is approved."""
    obj = model.objects.get(pk=pk)
    require_permission(model_admin_for(model), build_admin_request(ctx, method="POST"), "change", obj)


def require_jobs():
    """Outbound work only ever runs on the worker, never in the web process."""
    if not jobs_enabled():
        raise ToolError("Background jobs must be enabled to queue this operation.")


def check_fields(arguments, fields):
    if set(arguments) != set(fields):
        raise ToolError("Use exactly the fields specified by the tool schema.")


def revision(ctx, state):
    """Bind a state version to this grant without publishing a digest of guessable contact information."""
    return salted_hmac("mcp.delivery", f"{ctx.connection.pk}:{arguments_hash(state)}", algorithm="sha256").hexdigest()


def check_revision(supplied, current, status_tool):
    if not isinstance(supplied, str) or not constant_time_compare(supplied, current):
        raise ToolError(f"The target or its data changed. Run {status_tool} again before requesting approval.")
