"""Why a block entry (``{id?, block_type, data, admin_label?}``) cannot be stored."""

from django.core.exceptions import ValidationError

from apps.cms.models import validate_block_data


def block_entry_error(index, entry):
    """Why the entry at ``index`` cannot be stored, or None when it is valid.

    ``validate_block_data`` assumes well-formed data and can raise TypeError/AttributeError/KeyError on malformed
    input; those are reported as a format error instead of failing the whole request.
    """
    if not isinstance(entry, dict):
        return f"Block #{index + 1}: invalid format."
    block_type = entry.get("block_type", "")
    try:
        validate_block_data(block_type, entry.get("data", {}))
    except ValidationError as exc:
        return f"Block #{index + 1} ({block_type}): {exc.messages[0] if exc.messages else 'Validation error.'}"
    except (TypeError, AttributeError, KeyError):
        return f"Block #{index + 1} ({block_type}): Invalid block data format."
    return None


def validate_block_entries(entries) -> list[str]:
    """Every reason ``entries`` cannot replace a page's blocks; [] when the whole list is valid.

    One bad entry refuses the whole list: a replace that dropped it would delete the stored block it stands for.
    """
    if not isinstance(entries, list):
        return ["Invalid blocks data: expected a JSON array."]
    return [error for index, entry in enumerate(entries) if (error := block_entry_error(index, entry)) is not None]
