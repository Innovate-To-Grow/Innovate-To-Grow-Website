"""``search_records``: the admin changelist as data — its queryset, its search box, field filters, paging."""

from ...core import Tool, ToolError, register
from ...core.admin_request import require_permission
from ..bridge.guard import dict_arg, guarded, int_arg, list_arg, text_arg
from ..bridge.lookup import MODEL_PARAM, open_admin
from ..bridge.serialize import record_row
from .query import parse_filters, parse_ordering, selected_fields
from .search_fields import safe_search_admin, safe_search_fields

MAX_LIMIT = 50
# Paging stops here: past it, narrow the search with filters or ordering. Walking a whole table out page by page is
# a bulk export, which belongs in I2G Admin's own export (``view-mcp-rows`` caps the records per hour as well).
MAX_OFFSET = 1_000


@guarded
def search_records(ctx, arguments: dict) -> dict:
    model, model_admin, request = open_admin(ctx, arguments, method="GET")
    require_permission(model_admin, request, "view")
    queryset = model_admin.get_queryset(request)
    query = text_arg(arguments, "query", required=False)
    if query:
        if not model_admin.get_search_fields(request):
            raise ToolError(f"{model._meta.label} has no admin search; use filters instead (see describe_model).")
        fields = safe_search_fields(model, model_admin, request)
        if not fields:
            raise ToolError(
                f"{model._meta.label}'s admin search covers only fields hidden over MCP; use filters instead."
            )
        searcher = safe_search_admin(model_admin, fields)
        queryset, may_have_duplicates = searcher.get_search_results(request, queryset, query)
        if may_have_duplicates:
            queryset = queryset.distinct()
    filters = dict_arg(arguments, "filters")
    if filters:
        queryset = queryset.filter(**parse_filters(model, model_admin, request, filters))
    queryset = queryset.order_by(*parse_ordering(model, model_admin, request, list_arg(arguments, "ordering")))
    fields = selected_fields(model, model_admin, request, list_arg(arguments, "fields"))
    limit = int_arg(arguments, "limit", default=20, low=1, high=MAX_LIMIT)
    offset = int_arg(arguments, "offset", default=0, low=0, high=MAX_OFFSET)
    count = queryset.count()
    results = [record_row(obj, fields) for obj in queryset[offset : offset + limit]]
    ctx.count_rows(len(results))
    end = offset + limit
    found = {"model": model._meta.label, "count": count, "results": results}
    if end >= count:
        return {**found, "next_offset": None}
    if end > MAX_OFFSET:
        # The next page would start past the cap, which the offset argument refuses: offer no next_offset.
        note = (
            f"Paging stops at offset {MAX_OFFSET}: {count - end} more records match. Narrow the search with filters, "
            "query or ordering to reach them."
        )
        return {**found, "next_offset": None, "note": note}
    return {**found, "next_offset": end}


SEARCH_RECORDS = Tool(
    name="search_records",
    title="Search admin records",
    description=(
        "Search one I2G Admin model like its changelist: the admin's search box (query), field filters, ordering "
        "and paging. Returns count, results (pk, repr and fields) and next_offset. Use get_record for a full record."
    ),
    handler=search_records,
    input_schema={
        "properties": {
            "model": MODEL_PARAM,
            "query": {
                "type": "string",
                "description": "Text for the admin's search box (the search_fields describe_model lists).",
            },
            "filters": {
                "type": "object",
                "description": (
                    'Field lookups ANDed together, e.g. {"is_published": true, "year__gte": 2024, '
                    '"semester_id__in": ["<pk>", "<pk>"], "end_date__isnull": true}. One lookup at most per key '
                    "(exact, iexact, contains, icontains, in, gt, gte, lt, lte, startswith, istartswith, endswith, "
                    "iendswith, range, date, year, month, day, isnull); no traversal into related models."
                ),
            },
            "ordering": {
                "type": "array",
                "items": {"type": "string"},
                "description": 'Field names, "-" prefix for descending. Default: the admin\'s ordering.',
            },
            "fields": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Fields to return per result (default: the admin's list columns).",
            },
            "limit": {"type": "integer", "minimum": 1, "maximum": MAX_LIMIT, "default": 20},
            "offset": {
                "type": "integer",
                "minimum": 0,
                "maximum": MAX_OFFSET,
                "default": 0,
                "description": "Paging stops at this offset: narrow with filters or ordering to reach other records.",
            },
        },
        "required": ["model"],
    },
)

register(SEARCH_RECORDS)
