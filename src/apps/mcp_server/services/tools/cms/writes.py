"""What every CMS write shares: the rollback snapshot, storing a block list, and readable form errors.

A page write snapshots more than the page: its blocks (re-created on every block write), its embed widgets (whose
block references and sort orders a block write updates) and the redirects at its old and new route (a route change
retargets or creates them). The generic rollback then restores all of them, block ids included.
"""

from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.db.models import Q
from django.utils import timezone

from apps.cms.models import CMSBlock, CMSEmbedWidget, CMSPage, RouteRedirect
from apps.cms.services.pages.blocks import replace_page_blocks

from ..core import ToolError
from .lookup import block_entries, check_expected_updated_at, find_page, page_admin_request, serialize_page

PAGE_LABEL = "cms.cmspage"
BLOCKS_CHANGED = [{"changed": {"fields": ["blocks"]}}]


def snapshot_rows(page_pk, routes=()) -> list:
    """The rows a write to the page can change, fresh from the database."""
    page = CMSPage.objects.filter(pk=page_pk).first()
    rows = [page] if page is not None else []
    rows += list(CMSBlock.objects.filter(page_id=page_pk).order_by("sort_order"))
    rows += list(CMSEmbedWidget.objects.filter(page_id=page_pk).order_by("slug"))
    routes = [route for route in routes if route]
    if routes:
        touching = Q(source_path__in=routes) | Q(destination_path__in=routes)
        rows += list(RouteRedirect.objects.filter(touching).order_by("source_path"))
    return rows


def form_error_text(form) -> str:
    lines = []
    for field, errors in form.errors.items():
        label = "page" if field == NON_FIELD_ERRORS else field
        lines.extend(f"{label}: {error}" for error in errors)
    return "The page was not saved:\n" + "\n".join(lines)


def store_blocks(page, entries) -> list[str]:
    """``replace_page_blocks`` with its validation errors turned into a ToolError the AI can fix."""
    try:
        return replace_page_blocks(page, entries)
    except ValidationError as exc:
        raise ToolError("The blocks were not saved (nothing changed):\n" + "\n".join(exc.messages)) from exc


def edit_blocks(ctx, arguments: dict, edit) -> dict:
    """Run a block operation: ``edit(entries)`` returns the new entry list (ids kept) and a one-line summary.

    The page is locked for the call, checked against ``expected_updated_at`` and against the owner's change
    permission; the list is stored like the editor stores it, the page's ``updated_at`` moves (so a later write based
    on an older read is refused), and the change is logged in the admin history and the MCP audit.
    """
    page = find_page(arguments, lock=True)
    check_expected_updated_at(page, arguments.get("expected_updated_at"))
    page_admin, request = page_admin_request(ctx, "change", page)
    entries, summary = edit(block_entries(page))
    pending = ctx.begin_change("update", PAGE_LABEL, snapshot_rows(page.pk), object_pk=page.pk, object_repr=page)
    warnings = store_blocks(page, entries)
    CMSPage.objects.filter(pk=page.pk).update(updated_at=timezone.now())
    page.refresh_from_db()
    page_admin.log_change(request, page, BLOCKS_CHANGED)
    ctx.finish_change(pending, snapshot_rows(page.pk))
    return {"summary": summary, "warnings": warnings, "page": serialize_page(page)}
