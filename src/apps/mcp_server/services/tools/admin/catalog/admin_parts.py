"""The changelist and change-page settings of a ModelAdmin, described for an AI (filters, inlines, actions).

Everything is read through the admin's ``get_*`` hooks with the owner's request, so per-request customizations show
as the owner would see them. Names safe_orm hides never appear, not even as a filter or search field.
"""

from django.contrib.admin.utils import model_format_dict
from django.core.exceptions import FieldDoesNotExist

from ..bridge.exposure import is_exposed, is_exposed_target, split_actions
from ..bridge.fields import is_name_denied
from ..inlines.describe import READ_ONLY, inline_note
from ..records.search_fields import safe_search_fields

MAX_FILTER_CHOICES = 50
READ_ONLY_ACTION = "This model is read-only over MCP generic tools. See list_admin_actions for dedicated operations."


def list_display(model, model_admin, request) -> list[str]:
    names = [
        item if isinstance(item, str) else getattr(item, "__name__", "") for item in _display(model_admin, request)
    ]
    return [name for name in names if name and not is_name_denied(model, name)]


def _display(model_admin, request):
    return list(model_admin.get_list_display(request) or [])


def search_fields(model, model_admin, request) -> list[str]:
    """The fields ``search_records`` searches: the admin's, minus any that reach a hidden name or model."""
    return safe_search_fields(model, model_admin, request)


def list_filters(model, model_admin, request) -> list[dict]:
    """Field-based changelist filters (usable as search_records ``filters``); custom filter classes are skipped."""
    filters = []
    for item in model_admin.get_list_filter(request) or []:
        name = item[0] if isinstance(item, list | tuple) else item
        if not isinstance(name, str) or "__" in name or is_name_denied(model, name):
            continue
        entry = {"field": name}
        try:
            field = model._meta.get_field(name)
        except FieldDoesNotExist:
            continue
        if getattr(field, "choices", None):
            entry["choices"] = [{"value": v, "label": str(label)} for v, label in field.choices][:MAX_FILTER_CHOICES]
        elif field.is_relation:
            entry["field"] = getattr(field, "attname", name)
            entry["related_model"] = field.related_model._meta.label
        filters.append(entry)
    return filters


def inlines(model_admin, request, obj=None, *, reviewed=()) -> list[dict]:
    """The change page's inlines: their model, their fields, and how to edit their rows over MCP."""
    described = []
    from ..related.formsets import editable_fields, inline_fields, inline_permissions
    from .form_fields import describe_form_field

    for inline in model_admin.get_inline_instances(request, obj):
        child = inline.model
        if not is_exposed_target(child) and child._meta.label not in reviewed:
            continue
        fields = [name for name in _inline_fields(inline, request, obj) if not is_name_denied(child, name)]
        cls = inline.get_formset(request, obj)
        perms = inline_permissions(inline, cls, request, obj)
        described.append(
            {
                "model": child._meta.label,
                "fields": fields,
                "form_fields": [
                    describe_form_field(name, field) for name, field in inline_fields(cls, reviewed=reviewed).items()
                ],
                "permissions": perms,
                **(
                    {"operations": ["member.add_with_contacts", "member.contacts"]}
                    if model_admin.model._meta.label == "authn.Member"
                    else {}
                ),
                "create_fields": editable_fields(cls, reviewed=reviewed) if perms["add"] else [],
                "note": "Use inlines on this approved parent operation."
                if reviewed
                else _inline_note(inline, request, obj),
            }
        )
    return described


def _inline_note(inline, request, obj) -> str:
    """``inline_note``, plus the child's own admin form when the generic tools write the child on its own too."""
    note, label = inline_note(inline, request, obj), inline.model._meta.label
    if not is_exposed(inline.model, write=True):
        return note
    if note == READ_ONLY:
        return f"Inline rows are read-only here; edit them with create_record/update_record on {label}."
    return f"{note} Each row is also a {label} record: create_record/update_record on {label} use its own form."


def _inline_fields(inline, request, obj) -> list[str]:
    return [name for name in inline.get_fields(request, obj) if isinstance(name, str)]


def actions(model_admin, request) -> tuple[list[dict], list[dict]]:
    """The admin actions ``run_admin_action`` runs for this connection, and the others with the reason they are not
    offered."""
    model = model_admin.model
    offered, withheld = split_actions(model_admin, request)
    if offered and not is_exposed(model, write=True):
        # run_admin_action opens the model for writing, so it refuses every action of a model it may only read.
        withheld = {name: (action, READ_ONLY_ACTION) for name, action in offered.items()} | withheld
        offered = {}
    usable = [
        {"name": name, "description": action_description(model, description)}
        for name, (_func, _name, description) in offered.items()
    ]
    unavailable = [
        {"name": name, "description": action_description(model, description), "reason": reason}
        for name, ((_func, _name, description), reason) in withheld.items()
    ]
    return usable, unavailable


def action_description(model, description) -> str:
    """An action's description with ``%(verbose_name_plural)s`` filled in, as the action menu shows it."""
    try:
        return str(description) % model_format_dict(model._meta)
    except (KeyError, TypeError, ValueError):
        return str(description)
