"""Per-record Admin history. Never echo object representations or arbitrary text from change messages."""

import json

from django.contrib.admin.models import LogEntry
from django.contrib.admin.utils import quote
from django.urls import reverse

from apps.core.services.db_tools.safe_orm import field_output_name

from ...oauth.urls import issuer
from ...tools.admin.bridge.exposure import PRIVATE_LOGS, is_exposed
from ...tools.admin.bridge.fields import readable_fields
from ...tools.admin.bridge.guard import guarded, int_arg, text_arg
from ...tools.admin.bridge.lookup import MODEL_PARAM, PK_PARAM, load_object
from ...tools.admin.related.visibility import visible_columns
from ...tools.core import PermissionDeniedError, Tool
from ...tools.core.admin_request import build_admin_request, model_admin_for, require_permission
from ..framework.paths import registered
from ..inventory.routing import history_name
from ..protected.records import COLUMNS, columns


def _labels(ma, request, obj):
    model = ma.model
    if is_exposed(model):
        permitted = visible_columns(ma, request, obj)
    elif model._meta.label in COLUMNS:
        permitted = set(columns(model))
    else:
        return {}
    # Translate Django's field labels back to field names from the current whitelist.
    return {
        str(field.verbose_name).casefold(): field.name
        for field in readable_fields(model)
        if field_output_name(field) in permitted
    }


def _changed(text, labels):
    try:
        data = json.loads(text)
    except ValueError:
        return []
    fields = set()
    if isinstance(data, list):
        for item in data:
            change = item.get("changed") if isinstance(item, dict) else None
            if isinstance(change, dict) and "object" not in change and isinstance(change.get("fields"), list):
                fields.update(labels[key] for label in change["fields"] if (key := str(label).casefold()) in labels)
    return sorted(fields)


@guarded
def history(ctx, arguments):
    model, ma = registered(text_arg(arguments, "model"))
    name = history_name(model, ma)
    if model._meta.label in PRIVATE_LOGS:
        raise PermissionDeniedError("Read private assistant history in I2G Admin.")
    if not name:
        raise PermissionDeniedError("This model has no standard history page.")
    request = build_admin_request(ctx, method="GET")
    require_permission(ma, request, "view")
    obj = load_object(ma, request, text_arg(arguments, "pk"))
    log = model_admin_for(LogEntry)
    require_permission(log, request, "view")
    offset = int_arg(arguments, "offset", default=0, low=0, high=100000)
    opts = model._meta
    entries = (
        log.get_queryset(request)
        .filter(content_type__app_label=opts.app_label, content_type__model=opts.model_name, object_id=str(obj.pk))
        .order_by("action_time", "pk")
    )
    page = list(entries[offset : offset + 101])
    labels = _labels(ma, request, obj)
    result = []
    for entry in page[:100]:
        require_permission(log, request, "view", entry)
        result.append(
            {
                "id": str(entry.pk),
                "actor_id": str(entry.user_id),
                "time": entry.action_time,
                "action": entry.get_action_flag_display(),
                "changed_fields": _changed(entry.change_message, labels),
            }
        )
    ctx.count_rows(len(result))
    return {
        "model": opts.label,
        "pk": str(obj.pk),
        "entries": result,
        "next_offset": offset + 100 if len(page) > 100 else None,
        "admin_url": issuer() + reverse("admin:" + name, args=[quote(obj.pk)]),
        "note": "Only currently visible field names are listed. Review private notes and full details in I2G Admin.",
    }


HISTORY = Tool(
    "get_record_history",
    "View Admin history for a record",
    "List addition, change and deletion entries with safe field names for one registered record. Follow next_offset.",
    history,
    {
        "properties": {
            "model": MODEL_PARAM,
            "pk": PK_PARAM,
            "offset": {"type": "integer", "minimum": 0, "maximum": 100000},
        },
        "required": ["model", "pk"],
    },
)
