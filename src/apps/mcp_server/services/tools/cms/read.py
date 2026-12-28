"""Read-only CMS tools: list and read pages, the block types and their keys, and whether a route is free."""

from apps.cms.models import BLOCK_SCHEMAS, BLOCK_TYPE_CHOICES, CMSPage
from apps.cms.services.embed.block_refs import as_uuid
from apps.cms.services.routing.route_redirects import page_route_conflicts

from ..admin.records.chunks import OFFSET_PARAM, chunk, offset_arg
from ..core import Tool, ToolError, register
from ..core.results import to_json
from .lookup import block_entries, block_index, find_page, page_admin_request, page_data, page_schema

MAX_LIMIT = 100


def _bounded(value, default: int, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


STATUS_FILTER = {"type": "string", "enum": ["draft", "published", "archived"]}


def matching_pages(page_admin, request, arguments):
    queryset = page_admin.get_queryset(request)
    if arguments.get("status"):
        queryset = queryset.filter(status=arguments["status"])
    if arguments.get("query"):
        queryset, _duplicates = page_admin.get_search_results(request, queryset, str(arguments["query"]))
    return queryset.order_by("sort_order", "title", "pk")


def list_pages(ctx, arguments):
    page_admin, request = page_admin_request(ctx, "view")
    queryset = matching_pages(page_admin, request, arguments)
    limit = _bounded(arguments.get("limit"), 50, 1, MAX_LIMIT)
    offset = _bounded(arguments.get("offset"), 0, 0, 10**9)
    selected = list(queryset[offset : offset + limit])
    for page in selected:
        page_admin_request(ctx, "view", page)
    pages = [
        {
            "id": str(page.pk),
            "slug": page.slug,
            "route": page.route,
            "title": page.title,
            "status": page.status,
            "block_count": page._block_count,
            "updated_at": page.updated_at.isoformat(),
        }
        for page in selected
    ]
    return {"total": queryset.count(), "offset": offset, "limit": limit, "pages": pages}


def get_page(ctx, arguments):
    page = find_page(arguments)
    page_admin_request(ctx, "view", page)
    whole_list = arguments.get("blocks_as_json", False)
    if not isinstance(whole_list, bool):
        raise ToolError("'blocks_as_json' must be true or false.")
    if whole_list and "block_id" in arguments:
        raise ToolError("Use blocks_as_json for all blocks or block_id for one block, not both.")
    # Under READ COMMITTED the block query may see a later commit than find_page. Verify the
    # version after materializing the entries, before labelling any reply with the earlier timestamp.
    entries = block_entries(page)
    if not CMSPage.objects.filter(pk=page.pk, updated_at=page.updated_at).exists():
        raise ToolError(
            "The page changed during this read. Repeat cms_get_page. For a chunked read, discard all previous "
            "chunks and restart at offset 0."
        )
    if whole_list or "block_id" in arguments or "offset" in arguments:
        return _block_chunk(ctx, page, arguments, whole_list, entries)
    return page_data(page, entries)


def _block_chunk(ctx, page, arguments, whole_list, entries) -> dict:
    """D-17: one block's data or the complete ordered array, including IDs omitted by the normal read."""
    if not whole_list and not arguments.get("block_id"):
        raise ToolError("Give 'block_id' or blocks_as_json=true to read in chunks with 'offset'.")
    head = {"page_id": str(page.pk), "updated_at": page.updated_at.isoformat(), "format": "json"}
    if whole_list:
        head["block_count"] = len(entries)
        value = entries
    else:
        entry = entries[block_index(entries, arguments["block_id"])]
        head.update(block_id=entry["id"], block_type=entry["block_type"])
        value = entry["data"]
    ctx.count_rows(1)
    return {**head, **chunk(to_json(value), offset_arg(arguments))}


def block_types(ctx, arguments):
    page_admin_request(ctx, "view")
    types = [
        {"block_type": key, "label": label, **BLOCK_SCHEMAS.get(key, {"required": [], "optional": []})}
        for key, label in BLOCK_TYPE_CHOICES
    ]
    return {"block_types": types}


def check_route(ctx, arguments):
    page_admin_request(ctx, "view")
    route, conflicts = page_route_conflicts(str(arguments.get("route") or ""), exclude_page_id=_page_id(arguments))
    return {
        "route": route,
        "available": not conflicts,
        "conflicts": [{"code": conflict.code, "message": conflict.message} for conflict in conflicts],
    }


def _page_id(arguments):
    return as_uuid(arguments["page_id"]) if arguments.get("page_id") else None


register(
    Tool(
        name="cms_list_pages",
        title="List CMS pages",
        description=(
            "List CMS pages (id, slug, route, title, status, block count, updated_at), optionally filtered by status "
            "and a search query over title, slug and route, like the I2G Admin page list."
        ),
        handler=list_pages,
        input_schema={
            "type": "object",
            "properties": {
                "status": STATUS_FILTER,
                "query": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": MAX_LIMIT, "default": 50},
                "offset": {"type": "integer", "minimum": 0, "default": 0},
            },
        },
    ),
    Tool(
        name="cms_get_page",
        title="Read a CMS page",
        description=(
            "Read a CMS page, its URLs, block_count and blocks (id, block_type, sort_order, admin_label, data). "
            "If truncated_fields is present, nested lists may be replaced by cut markers. Never write back this "
            "partial read. Use blocks_as_json=true for "
            "the complete array or block_id for one block's data. Start at offset 0, follow next_offset until "
            "null and join the chunks before parsing JSON. Restart if updated_at or length changes between chunks. Pass "
            "that version as expected_updated_at when writing."
        ),
        handler=get_page,
        input_schema=page_schema(
            {
                "block_id": {"type": "string", "description": "One block of the page, its data read alone in chunks."},
                "blocks_as_json": {
                    "type": "boolean",
                    "description": "Read the entire ordered block list as JSON in chunks, including all IDs.",
                },
                "offset": OFFSET_PARAM,
            }
        ),
        single_record=True,  # a block chunk counts as one record, and still runs once the hourly budget is spent
    ),
    Tool(
        name="cms_block_types",
        title="List CMS block types",
        description="Every CMS block type with its label and the required and optional keys of its data.",
        handler=block_types,
    ),
    Tool(
        name="cms_check_route",
        title="Check a CMS route",
        description=(
            "Check whether a route is free for a CMS page (another page, a redirect, an app route or a reserved "
            "prefix may own it). Pass page_id to ignore that page's own route."
        ),
        handler=check_route,
        input_schema={
            "type": "object",
            "properties": {"route": {"type": "string"}, "page_id": {"type": "string"}},
            "required": ["route"],
        },
    ),
)
