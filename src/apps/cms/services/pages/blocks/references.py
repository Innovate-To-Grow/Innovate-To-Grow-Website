"""Update JSON references in the same transaction as the change to their target."""

from django.utils import timezone

from apps.cms.models import CMSBlock, CMSPage


def lock_block_pages(page_ids, *, nowait=False):
    """Lock candidates in editor order before rereading and locking the affected blocks."""
    return set(
        CMSPage.objects.select_for_update(nowait=nowait)
        .filter(pk__in=page_ids)
        .order_by("route", "pk")
        .values_list("pk", flat=True)
    )


def save_reference_changes(blocks):
    """Invalidate each block's public cache on commit and advance only the modified pages' versions."""
    changed_pages = set()
    for block in blocks:
        block.save(update_fields=["data", "updated_at"])
        changed_pages.add(block.page_id)
    CMSPage.objects.filter(pk__in=changed_pages).update(updated_at=timezone.now())


def detach_schedule(schedule_id):
    """Mirror the widget FK's SET_NULL for block pins inside the schedule deletion transaction."""
    pins = CMSBlock.objects.filter(block_type="embed_widget", data__schedule_id=str(schedule_id))
    page_ids = lock_block_pages(pins.values("page_id"))
    # An editor may have switched to a different schedule while the delete waited for the page.
    blocks = list(pins.filter(page_id__in=page_ids).select_for_update().order_by("pk"))
    for block in blocks:
        del block.data["schedule_id"]
    save_reference_changes(blocks)
