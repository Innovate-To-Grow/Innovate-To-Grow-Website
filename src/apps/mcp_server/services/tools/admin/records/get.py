"""``get_record``: one record as its admin change page shows it — fields, many-to-many selections, inlines."""

from apps.core.services.db_tools.safe_orm import record_repr

from ...core import Tool, register
from ...core.admin_request import require_permission
from ...members.lookup import admin_role
from ..bridge.form_only import ALLOWED_FORM_ONLY, is_listed
from ..bridge.guard import guarded, int_arg
from ..bridge.lookup import MODEL_PARAM, PK_PARAM, load_object, open_admin, pk_arg
from ..bridge.members import is_member_model
from ..bridge.serialize import MAX_INLINE_ROWS, admin_url, computed_data, inline_data, m2m_data, record_data


def editor_values(ma, request, obj):
    """Initial values for safe form-only fields such as ticket selectors and the HTML/plain selector."""
    label = ma.model._meta.label_lower
    if label not in ALLOWED_FORM_ONLY:
        return {}
    form = ma.get_form(request, obj, change=True)(instance=obj)
    data = {name: form[name].value() for name in form.fields if is_listed(ma.model, name)}
    if label == "mail.emailcampaign" and "body" in form.fields:
        data["body"] = form["body"].value()
    return {"form_values": data}


@guarded
def get_record(ctx, arguments: dict) -> dict:
    if "field" in arguments or "offset" in arguments:
        from .chunks import record_field_chunk  # D-17; imported here to keep this module's imports as they are

        return record_field_chunk(ctx, arguments)
    model, model_admin, request = open_admin(ctx, arguments, method="GET")
    require_permission(model_admin, request, "view")
    obj = load_object(model_admin, request, pk_arg(arguments))
    offset = int_arg(arguments, "inline_offset", default=0, low=0, high=1000000)
    limit = int_arg(arguments, "inline_limit", default=MAX_INLINE_ROWS, low=1, high=MAX_INLINE_ROWS)
    inlines = inline_data(model_admin, request, obj, offset=offset, limit=limit)
    remaining = {}
    start = int_arg(arguments, "m2m_offset", default=0, low=0, high=1000000)
    selections = m2m_data(obj, model_admin, request, offset=start, remaining=remaining)
    ctx.count_rows(1 + sum(len(inline["rows"]) for inline in inlines) + sum(map(len, selections.values())))
    record = {**record_data(obj, model_admin, request), **computed_data(obj, size=True)}
    if is_member_model(model):
        record["admin_role"] = admin_role(obj)
    return {
        "model": model._meta.label,
        "pk": str(obj.pk),
        "repr": record_repr(obj),
        "record": record,
        "many_to_many": selections,
        "many_to_many_next_offsets": remaining,
        "inlines": inlines,
        "admin_url": admin_url(obj),
        **editor_values(model_admin, request, obj),
    }


GET_RECORD = Tool(
    name="get_record",
    title="Get an admin record",
    description=(
        "Read one I2G Admin record by pk: its fields, many-to-many selections (pks), the rows of its inlines and "
        "a link to it in I2G Admin. Check form_values for editor values before update_record. When a result is cut for length, read one "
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
            "inline_offset": {
                "type": "integer",
                "minimum": 0,
                "description": "Use an inline's next_offset to continue reading child rows.",
            },
            "inline_limit": {"type": "integer", "minimum": 1, "maximum": MAX_INLINE_ROWS},
            "m2m_offset": {
                "type": "integer",
                "minimum": 0,
                "description": "Use many_to_many_next_offsets to page related IDs.",
            },
        },
        "required": ["model", "pk"],
    },
    single_record=True,
)

register(GET_RECORD)
