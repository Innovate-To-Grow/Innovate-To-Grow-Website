"""Stable block identity for CMS embed widgets.

A blocks widget names the page blocks it shows by ``CMSBlock.id`` (``CMSEmbedWidget.block_ids``). Every block writer
deletes a page's blocks and re-creates them from the posted list, so each writer re-creates a posted block with its
previous id (``plan_block_ids``): the widget keeps showing the same block when blocks are inserted, moved or edited,
and a block that is really removed is reported (``referenced_block_warnings``) instead of silently emptying a widget.

A payload in which no entry carries an id (an export, an editor tab or an AI proposal made before ids existed) keeps
the id of an unchanged block: an entry whose type and data equal a current block's takes that block's id.

The widget side (what a widget serves, its validation, keeping ``block_sort_orders`` in step) is ``widget_refs``.
"""

import uuid
from collections import Counter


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
    if owned and all(block_id is None for block_id in posted):
        posted = _ids_by_content(page.pk, entries)
    counts = Counter(block_id for block_id in posted if block_id is not None)
    ids = [block_id if block_id in owned and counts[block_id] == 1 else uuid.uuid4() for block_id in posted]
    return ids, referenced_block_warnings(page.pk, owned - set(ids))


def _ids_by_content(page_id, entries):
    """For an id-less payload: each entry takes the id of an unused current block with the same type and data
    (the block at the entry's own position first), or None."""
    from apps.cms.models import CMSBlock

    current = list(
        CMSBlock.objects.filter(page_id=page_id).order_by("sort_order").values_list("id", "block_type", "data")
    )
    unused = dict.fromkeys(range(len(current)))
    ids = []
    for index, entry in enumerate(entries):
        key = (entry.get("block_type"), entry.get("data")) if isinstance(entry, dict) else None
        candidates = ([index] if index in unused else []) + [i for i in unused if i != index]
        match = next((i for i in candidates if key is not None and current[i][1:] == key), None)
        if match is not None:
            unused.pop(match)
        ids.append(current[match][0] if match is not None else None)
    return ids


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


def _is_int(value):
    try:
        int(value)
    except (TypeError, ValueError):
        return False
    return not isinstance(value, bool)
