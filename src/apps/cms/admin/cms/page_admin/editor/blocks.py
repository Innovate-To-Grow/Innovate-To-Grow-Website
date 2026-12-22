"""Block persistence for the CMS page editor: the posted ``blocks_json`` stored through ``replace_page_blocks``."""

import json

from django.core.exceptions import ValidationError

from apps.cms.services.pages.blocks import replace_page_blocks


def save_blocks_from_json(request, page, messages):
    """Replace ``page``'s blocks with the posted ``blocks_json``; report problems through ``messages``.

    An absent ``blocks_json`` leaves the blocks alone. Invalid entries refuse the whole list (each is reported as a
    warning): storing only the valid ones would delete every stored block that failed, posted back unchanged
    included. The page form refuses such a save first; this guards any other caller.
    """
    blocks_json = request.POST.get("blocks_json", "")
    if not blocks_json:
        return
    try:
        blocks_data = json.loads(blocks_json)
    except json.JSONDecodeError:
        messages.error(request, "Invalid blocks JSON: could not parse input.")
        return
    if not isinstance(blocks_data, list):
        messages.error(request, "Invalid blocks data: expected a JSON array.")
        return
    try:
        warnings = replace_page_blocks(page, blocks_data)
    except ValidationError as exc:
        for message in exc.messages:
            messages.warning(request, message)
        messages.error(request, "The page's blocks were not saved: correct the invalid blocks and save again.")
        return
    for warning in warnings:
        messages.warning(request, warning)
