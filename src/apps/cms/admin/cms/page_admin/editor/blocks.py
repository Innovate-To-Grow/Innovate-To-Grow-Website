"""Block persistence for the CMS page editor: the posted ``blocks_json`` stored through ``replace_page_blocks``."""

import json

from django.core.exceptions import ValidationError

from apps.cms.services.pages.blocks import replace_page_blocks
from apps.cms.services.pages.sponsors.wall_locks import SponsorWallConflict


def save_blocks_from_json(request, page, messages) -> bool:
    """Store the posted list. Return False on failure so the Admin aborts the entire page save.

    An absent ``blocks_json`` leaves the blocks alone. Invalid entries refuse the whole list (each is reported as a
    warning): storing only the valid ones would delete every stored block that failed, posted back unchanged
    included. The page form refuses such a save first; this guards any other caller.
    """
    blocks_json = request.POST.get("blocks_json", "")
    if not blocks_json:
        return True
    try:
        blocks_data = json.loads(blocks_json)
    except json.JSONDecodeError:
        messages.error(request, "Invalid blocks JSON: could not parse input.")
        return False
    if not isinstance(blocks_data, list):
        messages.error(request, "Invalid blocks data: expected a JSON array.")
        return False
    try:
        warnings = replace_page_blocks(page, blocks_data)
    except SponsorWallConflict as exc:
        messages.error(request, f"The page was not saved. {exc.messages[0]}")
        return False
    except ValidationError as exc:
        for message in exc.messages:
            messages.warning(request, message)
        messages.error(request, "The page was not saved. Correct the invalid blocks and save again.")
        return False
    for warning in warnings:
        messages.warning(request, warning)
    return True
