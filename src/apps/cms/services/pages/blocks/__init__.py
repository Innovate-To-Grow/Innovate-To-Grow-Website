"""Writing a CMS page's block list without a request: the one path every block writer shares.

``validate_block_entries`` says why a posted list cannot be stored; ``replace_page_blocks`` stores a valid list in
place of the page's blocks, keeping the embed widgets that name them correct. The page editor (``blocks_json``) and
the MCP CMS tools both call it, so a block written by either is validated, normalized and id-planned the same way.
"""

from .replace import replace_page_blocks
from .validate import block_entry_error, validate_block_entries

__all__ = ["block_entry_error", "replace_page_blocks", "validate_block_entries"]
