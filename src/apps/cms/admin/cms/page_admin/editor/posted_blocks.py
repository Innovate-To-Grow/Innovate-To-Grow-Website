"""The block list the page editor posts (blocks_json): checked before a page save, kept after a form error.

A page save replaces every stored block of the page with the posted list, so one block that fails validation must
refuse the whole save. Dropping it instead would delete a stored block the editor posted back unchanged (its embed
host, widget or schedule may have been retired since it was saved) while the admin reports a successful save.
"""

import json

from django.core.exceptions import ValidationError

from apps.cms.models import validate_block_data


def parse_posted_blocks(raw):
    """The posted block list, or None when blocks_json is empty, not JSON or not a JSON array."""
    if not raw:
        return None
    try:
        blocks = json.loads(raw)
    except ValueError:
        return None
    return blocks if isinstance(blocks, list) else None


def posted_blocks(request):
    """The blocks a POST submitted, or None for any other request (the editor then starts from the stored blocks)."""
    if request is None or request.method != "POST":
        return None
    return parse_posted_blocks(request.POST.get("blocks_json", ""))


def block_error(index, block_data):
    """Why the block at ``index`` cannot be stored, or None when it is valid."""
    if not isinstance(block_data, dict):
        return f"Block #{index + 1}: invalid format."
    block_type = block_data.get("block_type", "")
    try:
        validate_block_data(block_type, block_data.get("data", {}))
    except ValidationError as exc:
        return f"Block #{index + 1} ({block_type}): {exc.messages[0] if exc.messages else 'Validation error.'}"
    except (TypeError, AttributeError, KeyError):
        return f"Block #{index + 1} ({block_type}): Invalid block data format."
    return None


def posted_block_errors(raw):
    """The errors that refuse a save of the posted blocks_json; [] when it is absent or every block is valid."""
    if not raw:
        return []
    try:
        blocks = json.loads(raw)
    except ValueError:
        return ["Invalid blocks JSON: could not parse input."]
    if not isinstance(blocks, list):
        return ["Invalid blocks data: expected a JSON array."]
    return [error for index, block in enumerate(blocks) if (error := block_error(index, block)) is not None]


class PostedBlocksFormMixin:
    """Page form mixin: a posted block that fails validation is a form error, so nothing is saved and the editor
    comes back with the blocks the admin submitted (build_editor_context) instead of losing them."""

    def clean(self):
        cleaned_data = super().clean()
        for message in posted_block_errors(self.data.get("blocks_json", "")):
            self.add_error(None, message)
        return cleaned_data
