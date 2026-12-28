"""What every CMS write shares: the rollback snapshot, storing a block list, and readable form errors.

A page write snapshots more than the page: its blocks (re-created on every block write), its embed widgets (whose
block references and sort orders a block write updates) and the redirects at its old and new route (a route change
retargets or creates them). The generic rollback then restores all of them, block ids included.
"""

from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.db.models import Q
from django.utils import timezone

from apps.cms.models import BLOCK_TYPE_CHOICES, CMSBlock, CMSEmbedWidget, CMSPage, RouteRedirect, Sponsor
from apps.cms.services.pages.blocks import replace_page_blocks, validate_block_entries
from apps.cms.services.pages.sponsors.wall import build_sponsor_wall

from ..core import ToolError
from ..core.results import MAX_RESULT_CHARS, fit, redact, to_json
from .gates import page_state
from .lookup import block_entries, check_expected_updated_at, find_page, page_admin_request, serialize_page

PAGE_LABEL = "cms.cmspage"
BLOCKS_CHANGED = [{"changed": {"fields": ["blocks"]}}]


def page_write_result(page, **details) -> dict:
    """Never offer a partial block list from a write, even if the page alone fits and only the receipt overflows."""
    result = {**details, "page": serialize_page(page)}
    if len(to_json(result)) <= MAX_RESULT_CHARS:
        return result
    del result["page"]["blocks"]
    return fit(
        result,
        "The page's blocks did not fit in this reply. Read them with cms_get_page, "
        "using blocks_as_json=true for the complete list in chunks.",
        omitted=("page.blocks",),
    )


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
    """``replace_page_blocks`` with its validation errors turned into a ToolError the AI can fix, and its warnings
    plus the sponsors a sponsor_custom_wall block picks but will not show."""
    try:
        warnings = replace_page_blocks(page, entries)
    except ValidationError as exc:
        raise ToolError("The blocks were not saved (nothing changed):\n" + "\n".join(exc.messages)) from exc
    return [*warnings, *sponsor_wall_warnings(page)]


def sponsor_wall_warnings(page) -> list[str]:
    """A sponsor_custom_wall block shows a picked sponsor only through the public sponsor wall: under a visible
    sponsor year of a sponsor that is not hidden. Name each picked sponsor the stored blocks will not show, and why."""
    picked = []
    blocks = page.blocks.filter(block_type="sponsor_custom_wall").order_by("sort_order", "created_at")
    for block in blocks:
        # The save stores sort_order as the 0-based position and sponsor_ids as lower-case UUID text.
        ids = block.data.get("sponsor_ids") if isinstance(block.data, dict) else None
        picked += [(block.sort_order + 1, sponsor_id) for sponsor_id in ids or []]
    if not picked:
        return []
    shown = {sponsor["id"] for year in build_sponsor_wall()["years"] for sponsor in year["sponsors"]}
    missing = {sponsor_id for _position, sponsor_id in picked if sponsor_id not in shown}
    sponsors = {str(sponsor.pk): sponsor for sponsor in Sponsor.objects.filter(pk__in=missing)}
    warnings = []
    for position, sponsor_id in picked:
        if sponsor_id in missing:
            reason = _not_shown(sponsors.get(sponsor_id))
            warnings.append(f"Block #{position} (sponsor_custom_wall) will not show sponsor {sponsor_id}: {reason}")
    return warnings


def _not_shown(sponsor) -> str:
    if sponsor is None:
        return "no sponsor has this id (find one with search_records on cms.Sponsor)."
    if sponsor.is_hidden:
        return f"'{sponsor.name}' is hidden. Unhide it with update_record on cms.Sponsor, or in I2G Admin."
    return (
        f"'{sponsor.name}' has no visible sponsor year. Add one (or unhide one) under Sponsor years on the sponsor's "
        "page in I2G Admin or use update_record with inlines."
    )


def review_block(ctx, arguments, block, index):
    """A patch reviews just the keys it can change. Replacing data can also remove omitted keys."""
    ctx.admin_review["block"] = {
        "position": index + 1,
        "block_type": block["block_type"],
        "admin_label": block["admin_label"],
    }
    previous = block["data"]
    if "data" in arguments:
        ctx.admin_review["previous"] = redact(previous)
    elif "data_patch" in arguments:
        ctx.admin_review["previous"] = redact({k: previous[k] for k in arguments["data_patch"] if k in previous})


def review_order(ctx, entries, order):
    types = dict(BLOCK_TYPE_CHOICES)
    names = {}
    for index, row in enumerate(entries, 1):
        name = row["admin_label"] or types.get(row["block_type"], row["block_type"])
        names[row["id"]] = f"#{index} · {name}"
    ctx.admin_review["edits"] = {"order": {"from": list(names.values()), "to": [names[key] for key in order]}}


def edit_blocks(ctx, arguments: dict, edit) -> dict:
    """Run a block operation: ``edit(entries)`` returns the new entry list (ids kept) and a one-line summary.

    The page is locked for the call, checked against ``expected_updated_at`` and against the owner's change
    permission; the list is stored like the editor stores it, the page's ``updated_at`` moves (so a later write based
    on an older read is refused), and the change is logged in the admin history and the MCP audit.
    """
    page = find_page(arguments, lock=True)
    check_expected_updated_at(page, arguments.get("expected_updated_at"))
    page_admin, request = page_admin_request(ctx, "change", page)
    current = block_entries(page)
    entries, summary = edit(current.copy())
    if entries == current:
        return page_write_result(page, summary="Nothing changed.", warnings=[])
    if page.status == "published" and not validate_block_entries(entries):
        ctx.admin_review["page"] = page_state(page)
        ctx.require_approval(
            ["Publishes changed blocks on the public website."], {"route": page.route, "changes": summary}
        )
    pending = ctx.begin_change("update", PAGE_LABEL, snapshot_rows(page.pk), object_pk=page.pk, object_repr=page)
    warnings = store_blocks(page, entries)
    CMSPage.objects.filter(pk=page.pk).update(updated_at=timezone.now())
    page.refresh_from_db()
    page_admin.log_change(request, page, BLOCKS_CHANGED)
    ctx.finish_change(pending, snapshot_rows(page.pk))
    return page_write_result(page, summary=summary, warnings=warnings)
