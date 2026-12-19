"""``describe_model``: what an AI needs before searching or writing a model, read from its ModelAdmin."""

from ...core import Tool, register
from ...core.admin_request import require_permission
from ..bridge.fields import is_name_denied, output_names
from ..bridge.form_only import is_settable
from ..bridge.guard import guarded
from ..bridge.lookup import MODEL_PARAM, open_admin
from . import admin_parts
from .form_fields import describe_form_field
from .permissions import admin_permissions


@guarded
def describe_model(ctx, arguments: dict) -> dict:
    model, model_admin, request = open_admin(ctx, arguments, method="GET")
    require_permission(model_admin, request, "view")
    opts = model._meta
    form = model_admin.get_form(request, None, change=False)
    readonly = [
        name
        for name in model_admin.get_readonly_fields(request, None)
        if isinstance(name, str) and not is_name_denied(model, name)
    ]
    return {
        "model": opts.label,
        "verbose_name": str(opts.verbose_name),
        "verbose_name_plural": str(opts.verbose_name_plural),
        "permissions": admin_permissions(model, model_admin, request),
        "fields": [
            describe_form_field(name, field)
            for name, field in form.base_fields.items()
            if is_settable(model, name, write=False)
        ],
        "readonly_fields": readonly,
        "record_fields": output_names(model),
        "list_display": admin_parts.list_display(model, model_admin, request),
        "search_fields": admin_parts.search_fields(model, model_admin, request),
        "list_filter": admin_parts.list_filters(model, model_admin, request),
        "ordering": [str(item) for item in (model_admin.get_ordering(request) or opts.ordering or [])],
        "date_hierarchy": model_admin.date_hierarchy,
        "inlines": admin_parts.inlines(model_admin, request),
        "actions": admin_parts.actions(model_admin, request),
    }


DESCRIBE_MODEL = Tool(
    name="describe_model",
    title="Describe an admin model",
    description=(
        "Describe one I2G Admin model: the fields of its admin form (type, value format, required, choices, help), "
        "read-only fields, the fields records show, search fields, filters, ordering, inlines, admin actions and "
        "your permissions. Read it before search_records, create_record, update_record or run_admin_action."
    ),
    handler=describe_model,
    input_schema={"properties": {"model": MODEL_PARAM}, "required": ["model"]},
)

register(DESCRIBE_MODEL)
