"""Block tools: replace, edit, insert, move and delete a page's blocks.

Each one edits the page's current block list in memory, ids included, and stores the whole list through
``replace_page_blocks``, exactly as the page editor does. Kept ids keep embed widgets that show a block pointing at
it; a widget that loses a block is reported in ``warnings``. Removing blocks needs an Admin's approval (``gates``):
``cms_delete_block`` is a full-access tool, and a replacement that removes blocks (``removal``) asks for one.
"""

from apps.cms.models import BLOCK_TYPE_CHOICES

from ..core import APPROVAL_NOTE, FULL, WRITE, Tool, ToolError, register
from . import gates
from .lookup import EXPECTED_UPDATED_AT, block_index, canonical_block_id, page_schema
from .writes import edit_blocks

BLOCK_ENTRY = {
    "type": "object",
    "properties": {
        "id": {
            "type": "string",
            "description": "An existing block's id (from cms_get_page). Send it with every block you keep or edit, so "
            "the block keeps its id and embed widgets showing it keep showing it.",
        },
        "block_type": {"type": "string", "enum": [key for key, _label in BLOCK_TYPE_CHOICES]},
        "data": {"type": "object", "description": "The block's content; see cms_block_types for its keys."},
        "admin_label": {"type": "string"},
    },
    "required": ["block_type", "data"],
}
BLOCK_ID = {"type": "string", "description": "The block's id, from cms_get_page."}
NEW_BLOCK_KEYS = ("block_type", "data", "admin_label")


def replace_blocks(ctx, arguments):
    blocks = arguments.get("blocks")
    if not isinstance(blocks, list):
        raise ToolError("blocks must be a list of blocks (see cms_block_types); [] removes them all.")
    if not arguments.get("expected_updated_at"):
        # A whole list cannot tell "keep this old text" from "I never saw the new text": without the version it was
        # built from, it would silently undo every edit made since.
        raise ToolError(REPLACE_NEEDS_VERSION)

    def edit(current):
        gates.block_removal(ctx, arguments, current, blocks)
        return blocks, f"Stored {len(blocks)} blocks."

    return edit_blocks(ctx, arguments, edit)


def update_block(ctx, arguments):
    if "data" in arguments and "data_patch" in arguments:
        raise ToolError("Give data (the whole new content) or data_patch (keys to change), not both.")
    if not any(key in arguments for key in ("data", "data_patch", "admin_label")):
        raise ToolError("Nothing to change: give data, data_patch or admin_label.")
    if "data_patch" in arguments and not isinstance(arguments["data_patch"], dict):
        raise ToolError("data_patch must be an object of the data keys to change.")

    def edit(entries):
        index = block_index(entries, arguments.get("block_id"))
        entry = dict(entries[index])
        if "data" in arguments:
            entry["data"] = arguments["data"]
        if "data_patch" in arguments:
            entry["data"] = {**entry["data"], **arguments["data_patch"]}
        if "admin_label" in arguments:
            entry["admin_label"] = arguments["admin_label"] or ""
        entries[index] = entry
        return entries, f"Updated block #{index + 1} ({entry['block_type']})."

    return edit_blocks(ctx, arguments, edit)


def insert_block(ctx, arguments):
    block = arguments.get("block")
    if not isinstance(block, dict):
        raise ToolError("block must be an object with block_type and data.")
    new_entry = {key: block[key] for key in NEW_BLOCK_KEYS if key in block}

    def edit(entries):
        index = arguments.get("index", len(entries))
        if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index <= len(entries):
            raise ToolError(f"index must be a whole number from 0 to {len(entries)} (the page has {len(entries)}).")
        entries.insert(index, new_entry)
        return entries, f"Inserted a {new_entry.get('block_type')} block at position {index + 1}."

    return edit_blocks(ctx, arguments, edit)


def move_blocks(ctx, arguments):
    order = [canonical_block_id(block_id) for block_id in arguments.get("order") or []]

    def edit(entries):
        by_id = {entry["id"]: entry for entry in entries}
        if len(order) != len(entries) or set(order) != set(by_id):
            raise ToolError("order must list every block id of the page exactly once (see cms_get_page).")
        return [by_id[block_id] for block_id in order], "Reordered the page's blocks."

    return edit_blocks(ctx, arguments, edit)


def delete_block(ctx, arguments):
    def edit(entries):
        index = block_index(entries, arguments.get("block_id"))
        removed = entries.pop(index)
        return entries, f"Deleted block #{index + 1} ({removed['block_type']})."

    return edit_blocks(ctx, arguments, edit)


_CONCURRENCY = {"expected_updated_at": EXPECTED_UPDATED_AT}
REPLACE_NEEDS_VERSION = (
    "Nothing was changed. Pass expected_updated_at (the page's updated_at from cms_get_page, or from your last CMS "
    "write's result): replacing the whole list must know which version of the page you edited, so that an edit made "
    "since is never reverted."
)
_REPLACE_CONCURRENCY = {
    "expected_updated_at": {
        "type": "string",
        "description": "Required: the page's updated_at from the cms_get_page read (or the last CMS write's result) "
        "the list is based on. The call is refused if the page changed since, so another person's edit is never "
        "reverted.",
    }
}
_STORED_LIKE_THE_EDITOR = (
    " The whole block list is validated and stored like the page editor saves it; one invalid block refuses the "
    "change. Embed widgets that lose a block are reported in warnings."
)

register(
    Tool(
        name="cms_replace_blocks",
        title="Replace a CMS page's blocks",
        description="Replace all blocks of a CMS page with the given list, in order. Send the id (from "
        "cms_get_page) of every block you keep or edit, so embed widgets showing it keep working; in a list without "
        "any ids, a block whose type and data are unchanged keeps its id. Removing blocks (a list with fewer blocks "
        "than the page has, or one that stores a block an embed widget shows under a new id) needs full access and "
        "an Admin's approval, except on a draft page that was never published: that call first returns a preview and "
        "an approval_url, and runs when called again with the same arguments after the approval."
        + _STORED_LIKE_THE_EDITOR,
        handler=replace_blocks,
        input_schema=page_schema(
            {"blocks": {"type": "array", "items": BLOCK_ENTRY}, **_REPLACE_CONCURRENCY},
            required=["blocks", "expected_updated_at"],
        ),
        access=WRITE,
    ),
    Tool(
        name="cms_update_block",
        title="Edit one CMS block",
        description="Change one block of a CMS page: data replaces its content, data_patch changes only the given "
        "top-level keys, admin_label renames it in the editor." + _STORED_LIKE_THE_EDITOR,
        handler=update_block,
        input_schema=page_schema(
            {
                "block_id": BLOCK_ID,
                "data": {"type": "object"},
                "data_patch": {"type": "object"},
                "admin_label": {"type": "string"},
                **_CONCURRENCY,
            },
            required=["block_id"],
        ),
        access=WRITE,
    ),
    Tool(
        name="cms_insert_block",
        title="Insert a CMS block",
        description="Insert a new block into a CMS page at index (0 = first; default: at the end)."
        + _STORED_LIKE_THE_EDITOR,
        handler=insert_block,
        input_schema=page_schema(
            {"index": {"type": "integer", "minimum": 0}, "block": BLOCK_ENTRY, **_CONCURRENCY}, required=["block"]
        ),
        access=WRITE,
        destructive=False,
    ),
    Tool(
        name="cms_move_blocks",
        title="Reorder CMS blocks",
        description="Reorder a CMS page's blocks: order lists every block id of the page once, in the new order.",
        handler=move_blocks,
        input_schema=page_schema(
            {"order": {"type": "array", "items": {"type": "string"}}, **_CONCURRENCY}, required=["order"]
        ),
        access=WRITE,
    ),
    Tool(
        name="cms_delete_block",
        title="Delete a CMS block",
        description="Remove one block from a CMS page (it can be restored by rolling back the call)."
        + _STORED_LIKE_THE_EDITOR
        + APPROVAL_NOTE,
        handler=delete_block,
        input_schema=page_schema({"block_id": BLOCK_ID, **_CONCURRENCY}, required=["block_id"]),
        access=FULL,
        preview=gates.delete_block_preview,
        approval_reason="Removes a block from a CMS page.",
    ),
)
