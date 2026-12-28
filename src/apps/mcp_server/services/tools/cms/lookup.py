"""Finding a CMS page from a tool's arguments and describing it the way every CMS tool returns it.

Every page tool takes the same page reference (``page_id``, ``slug`` or ``route``; one is enough), so the AI can use
whatever it has: an id from ``cms_list_pages``, a slug from the editor, or the path a user pasted.
"""

from django.conf import settings
from django.urls import reverse

from apps.cms.models import CMSPage
from apps.cms.models.content.cms.routing.routes import normalize_cms_route
from apps.cms.services.embed.block_refs import as_uuid
from apps.mcp_server.services.oauth.urls import issuer

from ..core import ToolError
from ..core.admin_request import build_admin_request, model_admin_for, require_permission

PAGE_REF_PROPERTIES = {
    "page_id": {"type": "string", "description": "The page's id (UUID). Give this, slug or route."},
    "slug": {"type": "string", "description": "The page's slug. Give this, page_id or route."},
    "route": {"type": "string", "description": "The page's public path, e.g. /about. Give this, page_id or slug."},
}

EXPECTED_UPDATED_AT = {
    "type": "string",
    "description": (
        "Optional: the page's updated_at from your last read. The write is refused if the page changed since, so a "
        "concurrent edit by someone else is never overwritten."
    ),
}


def page_schema(properties: dict | None = None, required=()) -> dict:
    """An input schema taking a page reference plus ``properties``. "One of page_id / slug / route" is checked by
    ``find_page``: several clients refuse ``anyOf`` at the top level of a tool schema."""
    return {"type": "object", "properties": {**PAGE_REF_PROPERTIES, **(properties or {})}, "required": list(required)}


def find_page(arguments: dict, *, lock: bool = False) -> CMSPage:
    """The page the arguments name, locked for update when ``lock`` (writes run inside the call's transaction)."""
    queryset = CMSPage.objects.select_for_update() if lock else CMSPage.objects.all()
    if arguments.get("page_id"):
        page_id = as_uuid(arguments["page_id"])
        if page_id is None:
            raise ToolError(f"'{arguments['page_id']}' is not a page id (a UUID).")
        page = queryset.filter(pk=page_id).first()
    elif arguments.get("slug"):
        slug = str(arguments["slug"]).strip()
        page = queryset.filter(slug=slug).first()
        if page is None and "/" in slug:  # a slug never holds "/": this is a path
            raise ToolError(f"No CMS page has the slug '{slug}'. A path such as /about goes in route, not slug.")
    elif arguments.get("route"):
        page = queryset.filter(route=normalize_cms_route(str(arguments["route"]))).first()
    else:
        raise ToolError("Name the page with page_id, slug or route.")
    if page is None:
        raise ToolError("No CMS page matches that reference. Use cms_list_pages to find it.")
    return page


def check_expected_updated_at(page: CMSPage, expected) -> None:
    """Refuse a write based on a stale read (optimistic concurrency)."""
    if expected and str(expected) != page.updated_at.isoformat():
        raise ToolError(
            f"The page changed since you read it (updated_at is now {page.updated_at.isoformat()}). Read it again "
            "with cms_get_page and redo the change on the current content."
        )


def page_admin_request(ctx, permission: str, page: CMSPage | None = None):
    """The CMSPage admin and a request acting as the owner, after checking ``permission`` like the admin UI."""
    page_admin = model_admin_for(CMSPage)
    request = build_admin_request(ctx, path="/admin/cms/cmspage/")
    require_permission(page_admin, request, permission, page)
    if page is not None:
        if not page_admin.get_queryset(request).filter(pk=page.pk).exists():
            raise ToolError("No CMS page matches that reference.")
        if permission in {"change", "delete"}:
            ctx.bind_rows([page, *page.blocks.all()])
    return page_admin, request


def admin_url(page: CMSPage) -> str:
    return issuer() + reverse("admin:cms_cmspage_change", args=[page.pk])


def public_url(page: CMSPage) -> str | None:
    base = (getattr(settings, "FRONTEND_URL", "") or "").rstrip("/")
    return base + page.route if base else None


def serialize_block(block) -> dict:
    return {
        "id": str(block.pk),
        "block_type": block.block_type,
        "sort_order": block.sort_order,
        "admin_label": block.admin_label,
        "data": block.data,
    }


def block_entries(page: CMSPage) -> list[dict]:
    """The page's blocks as the entries ``replace_page_blocks`` takes, ids included (so they are kept)."""
    return [serialize_block(block) for block in page.blocks.order_by("sort_order", "created_at", "pk")]


def canonical_block_id(value) -> str:
    """A block id as ``block_entries`` gives it (lower-case UUID text), in whatever case the AI sent it, like the
    page save matches ids; text that is no UUID stays as given, so an error can quote it."""
    parsed = as_uuid(value)
    return str(parsed) if parsed is not None else str(value)


def block_index(entries: list[dict], block_id) -> int:
    """Where the block ``block_id`` (any case) sits in ``entries``; ToolError when the page has no such block."""
    wanted = canonical_block_id(block_id)
    for index, entry in enumerate(entries):
        if entry["id"] == wanted:
            return index
    raise ToolError(f"The page has no block with id '{block_id}'. Read the page with cms_get_page.")


def serialize_page(page: CMSPage, *, blocks: bool = True) -> dict:
    return page_data(page, block_entries(page) if blocks else None)


def page_data(page: CMSPage, entries: list[dict] | None) -> dict:
    """The same representation for reads, receipts and checking whether the locked page fits in one reply."""
    data = {
        "id": str(page.pk),
        "slug": page.slug,
        "route": page.route,
        "title": page.title,
        "meta_description": page.meta_description,
        "page_css_class": page.page_css_class,
        "status": page.status,
        "sort_order": page.sort_order,
        "published_at": page.published_at,
        "updated_at": page.updated_at.isoformat(),
        "public_url": public_url(page),
        "admin_url": admin_url(page),
    }
    if entries is not None:
        data.update(block_count=len(entries), blocks=entries)
    return data
