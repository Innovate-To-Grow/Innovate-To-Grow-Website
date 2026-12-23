"""Deleting a CMS page: destructive, so the first call previews it and the delete runs only once an Admin approved
exactly that call in I2G Admin (``core.approvals``).

The admin's own guard applies: a page that an active redirect points to cannot be deleted (``has_delete_permission``
and ``get_deleted_objects`` of ``CMSPageAdmin``). The page and every row that goes with it (blocks, embed widgets)
are snapshotted first, so rolling the call back brings them all back with their ids.
"""

from apps.cms.models import CMSEmbedWidget

from ...audit.snapshots import rows_for_delete
from ..core import APPROVAL_NOTE, FULL, Tool, ToolError, register
from ..core.admin_request import require_permission
from .lookup import find_page, page_admin_request, page_schema, serialize_page
from .writes import PAGE_LABEL


def _blockers(page_admin, request, page) -> list[str]:
    _deleted, _counts, _perms_needed, protected = page_admin.get_deleted_objects([page], request)
    if _perms_needed and not protected:
        require_permission(page_admin, request, "delete", page)
        raise ToolError("Permission denied for related rows.")
    return [str(item) for item in protected]


def _deletable(ctx, arguments, *, lock=False):
    """The page, its admin and request, once the admin's redirect guard and the delete permission allow it."""
    page = find_page(arguments, lock=lock)
    page_admin, request = page_admin_request(ctx, "view", page)
    blockers = _blockers(page_admin, request, page)
    if blockers:
        raise ToolError(
            "This page cannot be deleted: " + " ".join(blockers) + " Retarget or deactivate the redirect first."
        )
    require_permission(page_admin, request, "delete", page)
    ctx.bind_rows(rows_for_delete([page]))
    return page, page_admin, request


def preview(ctx, arguments):
    page, _page_admin, _request = _deletable(ctx, arguments)
    return {
        "action": "Delete this CMS page and all its blocks.",
        "page": serialize_page(page, blocks=False),
        "blocks": page.blocks.count(),
        "embed_widgets": CMSEmbedWidget.objects.filter(page=page).count(),
    }


def delete_page(ctx, arguments):
    page, page_admin, request = _deletable(ctx, arguments, lock=True)
    pending = ctx.begin_change("delete", PAGE_LABEL, rows_for_delete([page]), object_pk=page.pk, object_repr=page)
    summary = {"deleted": str(page), "id": str(page.pk), "route": page.route}
    page_admin.log_deletions(request, [page])
    page_admin.delete_model(request, page)
    ctx.finish_change(pending, [])
    return summary


register(
    Tool(
        name="cms_delete_page",
        title="Delete a CMS page",
        description=(
            "Delete a CMS page with all its blocks. A page that an active redirect points to cannot be deleted. To "
            "take a page offline without deleting it, set its status to draft or archived with cms_update_page."
            + APPROVAL_NOTE
        ),
        handler=delete_page,
        input_schema=page_schema(),
        access=FULL,
        preview=preview,
        approval_reason="Deletes a CMS page with all its blocks.",
    ),
)
