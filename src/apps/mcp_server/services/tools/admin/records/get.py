"""``get_record``: one record as its admin change page shows it — fields, many-to-many selections, inlines."""

from apps.core.services.db_tools.safe_orm import record_repr

from ...core import Tool, register
from ...core.admin_request import require_permission
from ..bridge.guard import guarded
from ..bridge.lookup import MODEL_PARAM, PK_PARAM, load_object, open_admin, pk_arg
from ..bridge.serialize import admin_url, computed_data, inline_data, m2m_data, record_data


@guarded
def get_record(ctx, arguments: dict) -> dict:
    if "field" in arguments or "offset" in arguments:
        from .chunks import record_field_chunk  # D-17; imported here to keep this module's imports as they are

        return record_field_chunk(ctx, arguments)
    model, model_admin, request = open_admin(ctx, arguments, method="GET")
    require_permission(model_admin, request, "view")
    obj = load_object(model_admin, request, pk_arg(arguments))
    inlines = inline_data(model_admin, request, obj)
    ctx.count_rows(1 + sum(len(inline["rows"]) for inline in inlines))
    return {
        "model": model._meta.label,
        "pk": str(obj.pk),
        "repr": record_repr(obj),
        "record": {**record_data(obj), **computed_data(obj, size=True)},
        "many_to_many": m2m_data(obj),
        "inlines": inlines,
        "admin_url": admin_url(obj),
    }


GET_RECORD = Tool(
    name="get_record",
    title="Get an admin record",
    description=(
        "Read one I2G Admin record by pk: its fields, many-to-many selections (pks), the rows of its inlines and "
        "a link to it in I2G Admin. Read the record before update_record. When a result is cut for length, read one "
        "long field whole with 'field' and 'offset': it comes in chunks of up to 50,000 characters, each naming the "
        "next_offset to ask for (null after the last)."
    ),
    handler=get_record,
    input_schema={
        "properties": {
            "model": MODEL_PARAM,
            "pk": PK_PARAM,
            "field": {"type": "string", "description": "One field of the record, read alone in chunks."},
            "offset": {
                "type": "integer",
                "minimum": 0,
                "description": "With 'field': where the chunk starts (0, then the last chunk's next_offset).",
            },
        },
        "required": ["model", "pk"],
    },
    single_record=True,
)

register(GET_RECORD)
