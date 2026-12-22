"""The CMS writes that need an Admin's approval in I2G Admin: taking a published page off the site, moving it to
another URL, and removing blocks (the review's A-S4 list; ``cms_delete_page`` and ``cms_delete_block`` always need
one). Each stops before anything is stored (``ToolContext.require_approval``); below full access it is refused.

Editing, adding and reordering blocks, publishing a page and changing a draft stay plain writes: they never take
content off the public site. So a block list counts as removing blocks only when content leaves the page, counted the
way the save keeps blocks (``removal``), and a draft that was never published may lose blocks without an approval.
"""

from apps.cms.services.pages.blocks import validate_block_entries

from .lookup import (
    block_entries,
    block_index,
    check_expected_updated_at,
    find_page,
    page_admin_request,
    serialize_page,
)
from .removal import describe_block, removal

DRAFT = "draft"
PUBLISHED = "published"


def page_state(page) -> dict:
    """What a page change is compared against; take it before the form validates (``is_valid`` writes the page)."""
    return {"status": page.status, "route": page.route, "title": page.title}


def page_change(ctx, page, was: dict, keep_redirect) -> None:
    """Approval for a change that takes the published page ``was`` describes off the site or to another URL."""
    if was["status"] != PUBLISHED:
        return
    changes = {name: {"from": was[name], "to": getattr(page, name)} for name in ("status", "route")}
    changes = {name: change for name, change in changes.items() if change["from"] != change["to"]}
    reasons = []
    if "status" in changes:
        reasons.append("Takes a published page off the public site.")
    if "route" in changes:
        reasons.append("Moves a published page to another URL.")
    if not reasons:
        return
    preview = {
        "action": f"Change the published CMS page at {was['route']}",
        "page": {"id": str(page.pk), "title": was["title"], "route": was["route"], "status": was["status"]},
        "changes": changes,
    }
    if "route" in changes:
        preview["keep_previous_url_as_redirect"] = bool(keep_redirect)
    ctx.require_approval(reasons, preview)


def never_published_draft(page) -> bool:
    """Nothing of such a page has been on the public site (a blocks widget of an unpublished page is not served
    either). ``published_at`` is set the first time a page is saved as published; only rolling that save back
    clears it."""
    return page.status == DRAFT and page.published_at is None


def block_removal(ctx, arguments: dict, current: list[dict], blocks: list) -> None:
    """Approval for a replacement that removes blocks (``removal``): a list shorter than the page, or one that stores
    a block an embed widget shows under a new id. Blocks are matched as the save keeps them, so an edit sent without
    ids or with upper-case ids asks no one. Below full access the refusal names what is removed and what works at
    that level instead (``guidance``). A draft that was never published asks no one: nothing of it is public. An
    invalid list asks no one either: storing it refuses it, with the reasons."""
    if validate_block_entries(blocks):
        return
    page = find_page(arguments)
    if never_published_draft(page):
        return
    removed = removal(page, current, blocks)
    reasons = removed.reasons()
    if not reasons:
        return
    preview = {
        "action": f"Replace the blocks of the CMS page at {page.route}",
        "page": serialize_page(page, blocks=False),
        "removed_blocks": removed.not_kept,
        "blocks_before": removed.before,
        "new_blocks": removed.new_blocks,
        "blocks_after": removed.after,
    }
    ctx.require_approval(reasons, preview, guidance=removed.guidance())


def delete_block_preview(ctx, arguments: dict) -> dict:
    """What ``cms_delete_block`` would remove, for the Admin who approves it (a stale read asks no one)."""
    page = find_page(arguments)
    check_expected_updated_at(page, arguments.get("expected_updated_at"))
    page_admin_request(ctx, "change", page)
    entries = block_entries(page)
    index = block_index(entries, arguments.get("block_id"))
    return {
        "action": f"Remove block #{index + 1} from the CMS page at {page.route}",
        "page": serialize_page(page, blocks=False),
        "block": describe_block(entries[index], index),
        "blocks_after": len(entries) - 1,
    }
