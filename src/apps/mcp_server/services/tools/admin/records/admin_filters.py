"""Run only declared SimpleListFilters, with a choice that this user is offered by the changelist."""

from django.contrib.admin import SimpleListFilter
from django.contrib.admin.filters import RelatedFieldListFilter
from django.contrib.admin.utils import get_fields_from_path

from ...core import ToolError
from ...core.admin_request import model_admin_for
from ..bridge.fields import is_name_denied

ADMIN_FILTERS = {
    "type": "object",
    "description": "Admin sidebar filters by parameter and offered choice. See admin_filters in discovery.",
    "additionalProperties": {"type": "string"},
}
SELECTION_FILTERS = {
    "query": {"type": "string", "minLength": 1, "maxLength": 200, "pattern": r"\S"},
    "admin_filters": {**ADMIN_FILTERS, "minProperties": 1},
    "filters": {"type": "object", "minProperties": 1},
}

# Selecting a role would reveal the admin flag that the shared AI policy withholds.
INTERACTIVE = {("authn.Member", "account_type")}
MAX_CHOICES = 100


def filter_classes(ma, request):
    for entry in ma.get_list_filter(request) or ():
        if isinstance(entry, type) and issubclass(entry, SimpleListFilter):
            yield entry


# Django declares this path in the check-in log's sidebar. Only server-defined relations are accepted.
CHECK_IN_EVENT = "check_in__event"
RELATED = {("event.CheckInRecord", CHECK_IN_EVENT)}


class EventFilter(RelatedFieldListFilter):
    """Reuse Django's related filter with the Event admin's visible choices."""

    def __init__(self, request, params, model, model_admin):
        field = get_fields_from_path(model, CHECK_IN_EVENT)[-1]
        key = f"{CHECK_IN_EVENT}__{field.target_field.name}__exact"
        data = {key: params[CHECK_IN_EVENT]} if CHECK_IN_EVENT in params else {}
        super().__init__(field, request, data, model, model_admin, CHECK_IN_EVENT)

    def field_choices(self, field, request, model_admin):
        events = model_admin_for(field.related_model)
        if not events.has_view_or_change_permission(request):
            return []
        return [
            (obj.pk, str(obj))
            for obj in events.get_queryset(request)
            if events.has_view_or_change_permission(request, obj)
        ]


def allowed(ma, request):
    label = ma.model._meta.label
    if (label, CHECK_IN_EVENT) in RELATED and CHECK_IN_EVENT in ma.get_list_filter(request):
        yield CHECK_IN_EVENT, EventFilter
    for cls in filter_classes(ma, request):
        name = cls.parameter_name
        if (label, name) not in INTERACTIVE and not is_name_denied(ma.model, name):
            yield name, cls


def options(ma, request):
    filters = []
    for name, cls in allowed(ma, request):
        item = cls(request, {}, ma.model, ma)
        choices = [{"value": str(key), "label": str(title)} for key, title in item.lookup_choices]
        filters.append(
            {"parameter": name, "label": str(item.title), "choices": choices[:MAX_CHOICES], "total": len(choices)}
        )
    return filters


def apply_filters(ma, request, queryset, values):
    classes = dict(allowed(ma, request))
    if set(values) - set(classes):
        raise ToolError("Unknown or restricted Admin filter. Use the reported admin_filters.")
    for key, value in values.items():
        if not isinstance(value, str) or not ma.lookup_allowed(key, value, request):
            raise ToolError(f"I2G Admin does not allow this filter value for '{key}'.")
        request.GET[key] = value
    for name, cls in classes.items():
        if name in values:
            item = cls(request, {name: [values[name]]}, ma.model, ma)
            if values[name] not in {str(v) for v, _ in item.lookup_choices}:
                raise ToolError(f"Choose an available Admin filter option for '{name}'.")
            narrowed = item.queryset(request, queryset)
            if narrowed is not None:
                queryset = narrowed
    return queryset
