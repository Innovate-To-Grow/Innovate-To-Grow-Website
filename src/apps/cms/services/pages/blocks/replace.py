"""Replacing a page's blocks with a validated list, keeping block ids and embed widget references intact."""

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.cms.models import CMSBlock, CMSPage
from apps.cms.models.content.cms.block_types import normalize_block_data_for_storage
from apps.cms.services.embed.block_refs import plan_block_ids
from apps.cms.services.embed.widget_refs import pin_widget_refs, sync_widget_sort_orders
from apps.cms.services.pages.sponsors.wall_locks import guard_wall_write

from .validate import validate_block_entries


def replace_page_blocks(page, entries) -> list[str]:
    """Store ``entries`` as ``page``'s blocks, in order; return the warnings for embed widgets that lose blocks.

    Raises ``ValidationError`` (every entry's error) and changes nothing when any entry is invalid. The write follows
    the contract every block writer shares: lock the page, then its blocks (so an editor save, an import and an MCP
    call never interleave), pin widget refs, plan the ids (a posted id the page owns is kept, so widgets naming it
    keep showing it), delete, re-create, then mirror the widgets' new sort orders. ``bulk_create`` sends no
    ``post_save``, so the page's public cache entry is cleared explicitly once the transaction commits.
    """
    errors = validate_block_entries(entries)
    if errors:
        raise ValidationError(errors)
    pending = [_unsaved_block(index, entry) for index, entry in enumerate(entries)]
    with transaction.atomic():
        locked_page = CMSPage.objects.select_for_update().get(pk=page.pk)
        guard_wall_write(pending)  # bulk_create skips the CMSBlock pre_save signal.
        list(CMSBlock.objects.select_for_update().filter(page=locked_page))
        pin_widget_refs(locked_page.pk)
        block_ids, warnings = plan_block_ids(locked_page, entries)
        CMSBlock.objects.filter(page=locked_page).delete()
        for block, block_id in zip(pending, block_ids, strict=True):
            block.page = locked_page
            block.id = block_id
        if pending:
            CMSBlock.objects.bulk_create(pending)
        sync_widget_sort_orders(locked_page.pk)
        route = locked_page.route
        transaction.on_commit(lambda: cache.delete(f"cms:page:{route}"))
    return warnings


def _unsaved_block(index, entry):
    block_type = entry.get("block_type", "")
    return CMSBlock(
        block_type=block_type,
        sort_order=index,
        admin_label=entry.get("admin_label", "") or "",
        data=normalize_block_data_for_storage(block_type, entry.get("data", {})),
    )
