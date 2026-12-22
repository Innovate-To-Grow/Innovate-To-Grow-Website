"""What a ``cms_replace_blocks`` list removes from a page, counted the way the save keeps blocks.

The save (``replace_page_blocks``) plans the ids with ``plan_block_ids``: a block is kept when the list resends its id
(in any case), or, in a list without any ids, when an entry has the block's type and data. Every other entry is
stored as a new block. Content leaves the page only when the list is shorter than the page, or when a block an embed
widget shows is not kept (the widget stops showing it). A same-length list that edits blocks removes nothing:
``cms_update_block`` makes the same change at "Read and edit".
"""

from dataclasses import dataclass

from apps.cms.models import CMSEmbedWidget
from apps.cms.services.embed.block_refs import plan_block_ids
from apps.cms.services.embed.widget_refs import widget_blocks

NAMED = 10  # blocks a refusal names; the rest are counted
KEEPING = (
    "A block is kept when the list resends its id (from cms_get_page), or, in a list without any ids, when its type "
    "and data are unchanged."
)


def describe_block(entry: dict, index: int) -> dict:
    return {
        "id": entry["id"],
        "position": index + 1,
        "block_type": entry["block_type"],
        "admin_label": entry.get("admin_label") or "",
    }


@dataclass(frozen=True)
class Removal:
    """``not_kept``: the page's blocks the save would not keep (dropped, or replaced by an entry stored as a new
    block), described, with ``shown_in_widgets`` on those an embed widget shows; ``unlinked``: those blocks."""

    before: int
    after: int
    not_kept: list
    unlinked: list

    @property
    def dropped(self) -> int:
        return max(0, self.before - self.after)

    @property
    def new_blocks(self) -> int:
        return self.after - (self.before - len(self.not_kept))

    def reasons(self) -> list[str]:
        """Why the list needs an Admin's approval; empty when no content leaves the page."""
        reasons = []
        if self.dropped:
            reasons.append(f"Removes {self.dropped} block(s) from a CMS page.")
            if not self.after:
                reasons.append("Leaves the page with no content.")
        if self.unlinked:
            reasons.append(f"Takes {len(self.unlinked)} block(s) out of the embed widgets that show them.")
        return reasons

    def guidance(self) -> str:
        """What is removed, and what a connection that may not remove blocks can do instead."""
        if self.dropped:
            what = (
                f"The list has {self.after} block(s) and the page has {self.before}, so the save would not keep "
                f"{_names(self.not_kept)}."
            )
            instead = (
                f"To change content without removing blocks, keep all {self.before} of the page's blocks in the list, "
                "each with its id, or edit blocks one at a time with cms_update_block."
            )
        else:
            what = (
                f"The save would store {_names(self.unlinked)} under a new id, and an embed widget stops showing a "
                "block whose id changes."
            )
            instead = (
                "To keep a block in its widgets, resend its id with the new content, or edit it with cms_update_block."
            )
        return f"{what} {KEEPING} {instead}"


def removal(page, current: list[dict], blocks: list) -> Removal:
    """What storing the valid list ``blocks`` in place of ``current`` (the page's entries, ids included) removes."""
    planned, _warnings = plan_block_ids(page, blocks)
    kept = {str(block_id) for block_id in planned}
    shown = _widgets_showing(page)
    not_kept = []
    for index, entry in enumerate(current):
        if entry["id"] in kept:
            continue
        block = describe_block(entry, index)
        if entry["id"] in shown:
            block["shown_in_widgets"] = shown[entry["id"]]
        not_kept.append(block)
    unlinked = [block for block in not_kept if "shown_in_widgets" in block]
    return Removal(before=len(current), after=len(blocks), not_kept=not_kept, unlinked=unlinked)


def _widgets_showing(page) -> dict[str, list[str]]:
    """Block id → slugs of the page's blocks widgets that show the block now (by id, or by position for a widget
    whose ids no longer resolve, which is how the save pins it)."""
    shown: dict[str, list[str]] = {}
    for widget in CMSEmbedWidget.objects.filter(page_id=page.pk, widget_type="blocks").order_by("slug"):
        for block in widget_blocks(widget):
            shown.setdefault(str(block.pk), []).append(widget.slug)
    return shown


def _names(blocks: list) -> str:
    names = [_name(block) for block in blocks[:NAMED]]
    if len(blocks) > NAMED:
        names.append(f"{len(blocks) - NAMED} more")
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _name(block: dict) -> str:
    label = f' "{block["admin_label"]}"' if block["admin_label"] else ""
    slugs = block.get("shown_in_widgets", [])
    widgets = ", ".join(f'"{slug}"' for slug in slugs)
    shown = f"; shown by embed widget{'s' if len(slugs) > 1 else ''} {widgets}" if slugs else ""
    return f"#{block['position']} {block['block_type']}{label} (id {block['id']}{shown})"
