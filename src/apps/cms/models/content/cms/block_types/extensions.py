"""Registration hook for block types whose data is owned by an app above cms.

cms never imports those apps. An app that owns a block type's backing records registers a
``BlockExtension`` from its ``AppConfig.ready()``; validation, storage normalization and the
admin editor context then call into it by block type.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BlockExtension:
    block_type: str
    # Raises django.core.exceptions.ValidationError for data that must not be saved.
    validate: Callable[[dict], None]
    # Returns normalized data; must never raise on malformed input.
    normalize: Callable[[dict], dict] | None = None
    # Returns JSON-serializable editor context for the admin block editor (request may be None).
    editor_context: Callable[[object], dict] | None = None


_REGISTRY: dict[str, BlockExtension] = {}


def register_block_extension(extension: BlockExtension) -> None:
    """Register (or re-register) the extension for its block type."""
    _REGISTRY[extension.block_type] = extension


def get_block_extension(block_type: str) -> BlockExtension | None:
    return _REGISTRY.get(block_type)


def extension_editor_context(request) -> dict[str, dict]:
    """Editor context of every registered extension, keyed by block type.

    An extension whose context fails is left out (and logged) so one broken extension never takes the whole page
    editor down; its block type's picker then shows itself as unavailable.
    """
    context: dict[str, dict] = {}
    for block_type, extension in sorted(_REGISTRY.items()):
        if extension.editor_context is None:
            continue
        try:
            context[block_type] = extension.editor_context(request)
        except Exception:  # noqa: BLE001 - isolate the extension; the editor must still open.
            logger.exception("Block extension %r failed to build its editor context.", block_type)
    return context
