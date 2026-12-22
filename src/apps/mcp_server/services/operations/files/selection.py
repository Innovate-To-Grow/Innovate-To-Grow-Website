"""Export the rows the caller can select in the corresponding MCP changelist, without a paging limit."""

from ...tools.admin.records.admin_filters import SELECTION_FILTERS
from ...tools.admin.records.search import matching_rows
from ...tools.admin.related.selection import selected_rows
from ...tools.cms.read import STATUS_FILTER, matching_pages
from ...tools.core import ToolError
from ...tools.core.approvals import arguments_hash
from ...tools.core.results import redact
from ..framework.registry import PKS

CMS_PAGE = "cms.CMSPage"
BASE = {"all": {"const": True}, "pks": PKS}


def selection_fields(label):
    if label == CMS_PAGE:
        return {**BASE, "status": STATUS_FILTER, "query": SELECTION_FILTERS["query"]}
    return {
        **BASE,
        **SELECTION_FILTERS,
        "ordering": {"type": "array", "minItems": 1, "maxItems": 6, "items": {"type": "string"}},
    }


def export_selection(inv):
    from ..protected.records import COLUMNS, columns, search

    params, ma, request = inv.params, inv.ma, inv.request
    filtered = bool((SELECTION_FILTERS.keys() | {"status"}) & params.keys())
    if sum(["all" in params, "pks" in params, filtered]) != 1:
        raise ToolError("Give pks for selected rows, all=true for the full visible list, or changelist filters.")
    if redact(params) != params:
        raise ToolError("This selection includes a private field. Use the signed-in Admin export.")
    if "pks" in params:
        ids, chosen = selected_rows(ma, request, params["pks"], permission="view")
        if "ordering" not in params:
            return chosen.order_by("pk")
    elif not filtered and "ordering" not in params:
        return ma.get_queryset(request).order_by("pk")

    label = ma.model._meta.label
    if label == CMS_PAGE:
        return matching_pages(ma, request, params)
    if label in COLUMNS:
        result = search(inv, set(columns(ma.model)))
    else:
        result = matching_rows(ma, request, params)
    return result.filter(pk__in=ids) if "pks" in params else result


def bind_values(inv, rows):
    """Bind row order and computed columns, e.g. registration exports include the member's current contacts."""
    keys = inv.params["columns"]
    inv.ctx.bind_state(
        [arguments_hash([obj.pk, *(inv.ma.get_export_value(obj, name) for name in keys)]) for obj in rows]
    )
