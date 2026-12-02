"""Stable block identity for CMS embed widgets.

A blocks widget names the page blocks it shows by ``CMSBlock.id`` (``CMSEmbedWidget.block_ids``). Every block writer
deletes a page's blocks and re-creates them from the posted list, so each writer re-creates a posted block with its
previous id (``plan_block_ids``): the widget keeps showing the same block when blocks are inserted, moved or edited,
and a block that is really removed is reported (``referenced_block_warnings``) instead of silently emptying a widget.

``block_sort_orders`` is the pre-id reference, kept for a rolling deploy and for widgets saved before ids existed: it
is used only while ``block_ids`` is empty.
"""

import uuid
from collections import Counter

from django.core.exceptions import ValidationError


def as_uuid(value):
    """``value`` as a UUID, or None when it is not one."""
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        return None


def plan_block_ids(page, entries):
    """The id each posted entry is re-created with, and the warnings for referenced blocks the save removes.

    An entry keeps its posted ``id`` when that id is a block of ``page`` and no other entry posts it; any other entry
    (new, copied from another page, or a duplicate) gets a fresh id. Call it after locking the page's blocks and
    before deleting them.
    """
    from apps.cms.models import CMSBlock

    owned = set(CMSBlock.objects.filter(page_id=page.pk).values_list("id", flat=True)) if page.pk else set()
    posted = [as_uuid(entry.get("id")) if isinstance(entry, dict) else None for entry in entries]
    counts = Counter(block_id for block_id in posted if block_id is not None)
    ids = [block_id if block_id in owned and counts[block_id] == 1 else uuid.uuid4() for block_id in posted]
    return ids, referenced_block_warnings(page.pk, owned - set(ids))


def referenced_block_warnings(page_id, removed_ids):
    """One message per blocks widget of the page that references a block in ``removed_ids``."""
    from apps.cms.models import CMSEmbedWidget

    removed = {str(block_id) for block_id in removed_ids}
    if not page_id or not removed:
        return []
    warnings = []
    for widget in CMSEmbedWidget.objects.filter(page_id=page_id, widget_type="blocks").order_by("slug"):
        refs = [str(block_id) for block_id in widget.block_ids or []]
        lost = [block_id for block_id in refs if block_id in removed]
        if not lost:
            continue
        outcome = "now shows nothing" if len(lost) == len(refs) else "no longer shows them"
        warnings.append(
            f'Embed widget "{widget.slug}" referenced {len(lost)} removed block(s) and {outcome}; '
            "edit the widget to choose its blocks again."
        )
    return warnings


def widget_blocks(widget):
    """The blocks a blocks widget shows, in its declared order (by id; by sort order for a widget without ids)."""
    from apps.cms.models import CMSBlock

    blocks = CMSBlock.objects.filter(page_id=widget.page_id)
    if widget.block_ids:
        ids = [block_id for block_id in map(as_uuid, widget.block_ids) if block_id is not None]
        by_id = {block.id: block for block in blocks.filter(id__in=ids)}
        return [by_id[block_id] for block_id in ids if block_id in by_id]
    sort_orders = [order for order in (widget.block_sort_orders or []) if isinstance(order, int)]
    by_order = {block.sort_order: block for block in blocks.filter(sort_order__in=sort_orders)}
    return [by_order[order] for order in sort_orders if order in by_order]


def ids_for_sort_orders(page_id, sort_orders):
    """The ids of the page's blocks at ``sort_orders`` (unknown positions dropped), in sort order."""
    from apps.cms.models import CMSBlock

    wanted = {int(order) for order in sort_orders if _is_int(order)}
    rows = CMSBlock.objects.filter(page_id=page_id, sort_order__in=wanted).order_by("sort_order", "created_at")
    return [str(block_id) for block_id in rows.values_list("id", flat=True)]


def sort_orders_for_ids(page_id, block_ids):
    """The current sort orders of the page's blocks in ``block_ids``, in the ids' order."""
    from apps.cms.models import CMSBlock

    ids = [block_id for block_id in map(as_uuid, block_ids or []) if block_id is not None]
    orders = dict(CMSBlock.objects.filter(page_id=page_id, id__in=ids).values_list("id", "sort_order"))
    return [orders[block_id] for block_id in ids if block_id in orders]


def widget_sort_orders(widget):
    """The sort orders the widget's blocks have now (what the widget admin's checkboxes show)."""
    if widget.block_ids:
        return sort_orders_for_ids(widget.page_id, widget.block_ids)
    return list(widget.block_sort_orders or [])


def clean_widget_block_refs(widget):
    """Validate a blocks widget's references and keep ``block_ids`` and ``block_sort_orders`` in step.

    ``block_ids`` is authoritative; a widget written with sort orders only (pre-id code, a CLI write) gets the ids of
    the blocks at those positions now.
    """
    refs = widget.block_ids or []
    if not isinstance(refs, list):
        raise ValidationError({"block_ids": "Must be a list of block ids."})
    if refs:
        ids = list(dict.fromkeys(str(block_id) for block_id in map(as_uuid, refs) if block_id is not None))
        orders = dict(widget.page.blocks.filter(id__in=ids).values_list("id", "sort_order"))
        widget.block_ids = [block_id for block_id in ids if uuid.UUID(block_id) in orders]
        widget.block_sort_orders = [orders[uuid.UUID(block_id)] for block_id in widget.block_ids]
    else:
        orders = widget.block_sort_orders or []
        if not isinstance(orders, list):
            raise ValidationError({"block_sort_orders": "Must be a list of integers."})
        widget.block_ids = ids_for_sort_orders(widget.page_id, orders)
        widget.block_sort_orders = sort_orders_for_ids(widget.page_id, widget.block_ids)
    if not widget.block_ids:
        raise ValidationError({"block_sort_orders": "Must reference at least one existing block on the page."})


def _is_int(value):
    try:
        int(value)
    except (TypeError, ValueError):
        return False
    return not isinstance(value, bool)
