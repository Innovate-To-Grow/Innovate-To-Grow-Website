"""``describe_model``: what an AI needs before searching or writing a model, read from its ModelAdmin."""

from ...core import Tool, register
from ...core.admin_request import require_permission
from ..bridge.fields import is_name_denied
from ..bridge.form_only import is_settable
from ..bridge.guard import guarded
from ..bridge.lookup import MODEL_PARAM, PK_PARAM, load_object, open_admin
from ..bridge.serialize import computed_fields
from ..records.admin_filters import options
from ..related.uploads import UPLOAD_FORMAT, is_upload
from ..related.visibility import visible_columns
from . import admin_parts
from .admin_only import admin_only_features
from .form_fields import describe_form_field
from .notes import model_notes
from .permissions import admin_permissions, effective


@guarded
def describe_model(ctx, arguments: dict) -> dict:
    model, model_admin, request = open_admin(ctx, arguments, method="GET")
    require_permission(model_admin, request, "view")
    opts = model._meta
    obj = load_object(model_admin, request, arguments.get("pk")) if "pk" in arguments else None
    form = model_admin.get_form(request, obj, change=obj is not None)(instance=obj)
    readonly = [
        name
        for name in model_admin.get_readonly_fields(request, obj)
        if isinstance(name, str) and not is_name_denied(model, name)
    ]
    actions, unavailable_actions = admin_parts.actions(model_admin, request)
    permissions = admin_permissions(model, model_admin, request, obj)
    inlines = admin_parts.inlines(model_admin, request, obj)
    edits = any(any(item["permissions"].values()) for item in inlines)
    described = {
        "model": opts.label,
        "verbose_name": str(opts.verbose_name),
        "verbose_name_plural": str(opts.verbose_name_plural),
        "permissions": permissions,
        "effective_permissions": effective(
            permissions, ctx.connection, inline_writes=edits and permissions["change" if obj else "add"]
        ),
        "fields": [
            {**describe_form_field(name, field), **({"format": UPLOAD_FORMAT} if is_upload(model, name) else {})}
            for name, field in form.fields.items()
            if not field.disabled and (is_settable(model, name) or is_upload(model, name))
        ],
        "readonly_fields": readonly,
        "record_fields": sorted(visible_columns(model_admin, request, obj)),
        "list_display": admin_parts.list_display(model, model_admin, request),
        "search_fields": admin_parts.search_fields(model, model_admin, request),
        "admin_filters": options(model_admin, request),
        "list_filter": admin_parts.list_filters(model, model_admin, request),
        "ordering": [str(item) for item in (model_admin.get_ordering(request) or opts.ordering or [])],
        "date_hierarchy": model_admin.date_hierarchy,
        "inlines": inlines,
        "actions": actions,
        "unavailable_actions": unavailable_actions,
    }
    computed = computed_fields(model)
    if computed:
        described["computed_record_fields"] = computed
    admin_only = admin_only_features(model)
    if admin_only:
        described["admin_only"] = admin_only
    notes = model_notes(model)
    if notes:
        described["notes"] = notes
    return described


DESCRIBE_MODEL = Tool(
    name="describe_model",
    title="Describe an admin model",
    description=(
        "Describe one I2G Admin model: the fields of its admin form (type, value format, required, choices, help), "
        "read-only fields, the fields records show, search fields, filters, ordering, inlines, admin actions (and "
        "why any are unavailable to you), custom pages and their MCP workflows, notes, and your permissions. "
        "Pass pk for the actual change form. Read it before search_records, create_record, update_record or run_admin_action."
    ),
    handler=describe_model,
    input_schema={"properties": {"model": MODEL_PARAM, "pk": PK_PARAM}, "required": ["model"]},
)

register(DESCRIBE_MODEL)
