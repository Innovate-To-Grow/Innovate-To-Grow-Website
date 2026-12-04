"""The widget side of stable block ids: what a blocks widget serves, its validation, and keeping its two references
in step across page saves.

``block_ids`` is the reference; ``block_sort_orders`` mirrors the referenced blocks' current positions. Every block
writer calls ``pin_widget_refs`` before it replaces a page's blocks and ``sync_widget_sort_orders`` afterwards, so
the mirror stays current. A widget none of whose ids resolve (blocks re-created by pre-id code during a rolling
deploy) is served and validated by its sort orders, and the next save pins it to the blocks at those positions.
"""

import uuid

from django.core.exceptions import ValidationError

from .block_refs import as_uuid, ids_for_sort_orders, sort_orders_for_ids


def resolved_block_ids(page_id, refs):
    """The ids in ``refs`` that are blocks of the page, as strings, deduplicated, in ``refs`` order."""
    from apps.cms.models import CMSBlock

    ids = list(dict.fromkeys(block_id for block_id in map(as_uuid, refs or []) if block_id is not None))
    owned = set(CMSBlock.objects.filter(page_id=page_id, id__in=ids).values_list("id", flat=True))
    return [str(block_id) for block_id in ids if block_id in owned]


def widget_blocks(widget):
    """The blocks a blocks widget shows, in its declared order (by sort order when none of its ids resolve)."""
    from apps.cms.models import CMSBlock

    blocks = CMSBlock.objects.filter(page_id=widget.page_id)
    ids = [uuid.UUID(block_id) for block_id in resolved_block_ids(widget.page_id, widget.block_ids)]
    if ids:
        by_id = {block.id: block for block in blocks.filter(id__in=ids)}
        return [by_id[block_id] for block_id in ids]
    sort_orders = [order for order in (widget.block_sort_orders or []) if isinstance(order, int)]
    by_order = {block.sort_order: block for block in blocks.filter(sort_order__in=sort_orders)}
    return [by_order[order] for order in sort_orders if order in by_order]


def widget_sort_orders(widget):
    """The sort orders the widget's blocks have now (what the widget admin's checkboxes show)."""
    return sort_orders_for_ids(widget.page_id, widget.block_ids) or list(widget.block_sort_orders or [])


def clean_widget_block_refs(widget):
    """Validate a blocks widget's references and keep ``block_ids`` and ``block_sort_orders`` in step.

    The ids win, unless the caller changed only the sort orders (or the page) of a saved widget, as a CLI or AI
    database write does: the widget then takes the ids of the blocks at the new positions.
    """
    refs, orders = widget.block_ids or [], widget.block_sort_orders or []
    if not isinstance(refs, list):
        raise ValidationError({"block_ids": "Must be a list of block ids."})
    if not isinstance(orders, list):
        raise ValidationError({"block_sort_orders": "Must be a list of integers."})
    ids = [] if _sort_orders_rewritten(widget, refs, orders) else resolved_block_ids(widget.page_id, refs)
    widget.block_ids = ids or ids_for_sort_orders(widget.page_id, orders)
    widget.block_sort_orders = sort_orders_for_ids(widget.page_id, widget.block_ids)
    if not widget.block_ids:
        raise ValidationError({"block_sort_orders": "Must reference at least one existing block on the page."})


def _sort_orders_rewritten(widget, refs, orders):
    """True when a saved widget keeps its stored ids but its sort orders or page changed."""
    if widget._state.adding:
        return False
    stored = type(widget).objects.filter(pk=widget.pk).values("page_id", "block_ids", "block_sort_orders").first()
    if stored is None:
        return False
    if [str(ref) for ref in stored["block_ids"] or []] != [str(ref) for ref in refs]:
        return False
    return stored["block_sort_orders"] != orders or stored["page_id"] != widget.page_id


def _page_widgets(page_id):
    from apps.cms.models import CMSEmbedWidget

    return CMSEmbedWidget.objects.filter(page_id=page_id, widget_type="blocks").order_by("slug")


def pin_widget_refs(page_id):
    """Before a page's blocks are replaced: give each widget none of whose ids resolve the ids of its positions."""
    for widget in _page_widgets(page_id):
        if widget.block_sort_orders and not resolved_block_ids(page_id, widget.block_ids):
            widget.block_ids = ids_for_sort_orders(page_id, widget.block_sort_orders)
            widget.save(update_fields=["block_ids", "updated_at"])


def sync_widget_sort_orders(page_id):
    """After a page's blocks were replaced: mirror each widget's blocks' new positions (empty when all were removed)."""
    for widget in _page_widgets(page_id):
        orders = sort_orders_for_ids(page_id, widget.block_ids)
        if orders != widget.block_sort_orders:
            widget.block_sort_orders = orders
            widget.save(update_fields=["block_sort_orders", "updated_at"])
