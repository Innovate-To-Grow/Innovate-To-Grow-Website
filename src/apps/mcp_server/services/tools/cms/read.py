"""Read-only CMS tools: list and read pages, the block types and their keys, and whether a route is free."""

from apps.cms.models import BLOCK_SCHEMAS, BLOCK_TYPE_CHOICES
from apps.cms.services.embed.block_refs import as_uuid
from apps.cms.services.routing.route_redirects import page_route_conflicts

from ..admin.records.chunks import OFFSET_PARAM, chunk, offset_arg
from ..core import Tool, ToolError, register
from ..core.results import to_json
from .lookup import block_entries, block_index, find_page, page_admin_request, page_schema, serialize_page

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
    if "block_id" in arguments or "offset" in arguments:
        return _block_chunk(ctx, page, arguments)
    return serialize_page(page)


def _block_chunk(ctx, page, arguments) -> dict:
    """D-17: one block's data as JSON text, one chunk from ``offset`` (``admin.records.chunks``)."""
    if not arguments.get("block_id"):
        raise ToolError("Give 'block_id' (a block id from cms_get_page) to read its data in chunks with 'offset'.")
    entries = block_entries(page)
    entry = entries[block_index(entries, arguments["block_id"])]
    ctx.count_rows(1)
    head = {"page_id": str(page.pk), "block_id": entry["id"], "block_type": entry["block_type"], "format": "json"}
    return {**head, **chunk(to_json(entry["data"]), offset_arg(arguments))}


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
            "Read a CMS page with all its blocks (id, block_type, sort_order, admin_label, data), its public URL and "
            "its I2G Admin URL. Pass updated_at back as expected_updated_at on a write to refuse it if the page "
            "changed meanwhile. When a page is cut for length, read one block's data whole with 'block_id' and "
            "'offset': its JSON text comes in chunks of up to 50,000 characters, each naming the next_offset to ask "
            "for (null after the last)."
        ),
        handler=get_page,
        input_schema=page_schema(
            {
                "block_id": {"type": "string", "description": "One block of the page, its data read alone in chunks."},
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
