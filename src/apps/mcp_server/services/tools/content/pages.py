"""D-9: ``cms_duplicate_page``, the page list's *Duplicate selected pages as drafts* for one page: a draft copy with
all its blocks at a free ``<slug>-copy[-N]`` slug and route (``apps.cms.services.pages.duplicate_page``). The copy is
a draft, so nothing new goes live; it is logged in the admin history, and a rollback removes it."""

from django.core.exceptions import ValidationError

from apps.cms.services.pages import duplicate_page as copy_page

from ..cms.lookup import find_page, page_admin_request, page_schema, serialize_page
from ..cms.writes import PAGE_LABEL, snapshot_rows
from ..core import WRITE, Tool, ToolError, register
from ..core.admin_request import collected_messages


def duplicate_page(ctx, arguments: dict) -> dict:
    source = find_page(arguments)
    page_admin_request(ctx, "view", source)
    page_admin, request = page_admin_request(ctx, "add")  # the admin's action asks for add permission
    try:
        copy = copy_page(source)
    except ValidationError as exc:
        raise ToolError(f'I2G Admin could not copy "{source.title}": {" ".join(exc.messages)}') from exc
    page_admin.log_addition(request, copy, f"Duplicated from {source.title} ({source.route}) as a draft.")
    pending = ctx.begin_change("create", PAGE_LABEL, [], object_pk=copy.pk, object_repr=copy)
    ctx.finish_change(pending, snapshot_rows(copy.pk))
    return {
        "source_id": str(source.pk),
        "page": serialize_page(copy, blocks=False),
        "block_count": copy.blocks.count(),
        "messages": collected_messages(request),
    }


register(
    Tool(
        name="cms_duplicate_page",
        title="Duplicate a CMS page",
        description=(
            "Copy a CMS page and all its blocks into a new draft, as I2G Admin's Duplicate action does: the copy gets "
            "a free <slug>-copy slug and route and the title '<title> (Copy)'. Rename it and change its route with "
            "cms_update_page, edit its blocks with the cms_*_block tools, and publish it when it is ready. "
            "If a selected sponsor is missing or being merged, refresh the source and check its walls before retrying."
        ),
        handler=duplicate_page,
        input_schema=page_schema(),
        access=WRITE,
        destructive=False,
    )
)
