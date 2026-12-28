"""Fold sponsors that are the same organization into one."""

from django.db import transaction
from django.utils import timezone

from apps.cms.models import CMSBlock, CMSPage, Sponsor, SponsorAlias, SponsorYear

from .wall_locks import SponsorWallConflict, guard_wall_merge


def _picks_source(block, merged_ids: set[str]) -> bool:
    ids = block.data.get("sponsor_ids") if isinstance(block.data, dict) else None
    return isinstance(ids, list) and any(isinstance(item, str) and item in merged_ids for item in ids)


def custom_walls_for_merge(merged_ids: set[str], *, lock: bool) -> list[CMSBlock]:
    """Lock affected parents before blocks, as the editor does. Reread after waiting for any page save."""
    walls = CMSBlock.objects.filter(block_type="sponsor_custom_wall")
    if not lock:
        return [block for block in walls if _picks_source(block, merged_ids)]
    candidates = {b.page_id for b in walls.only("page_id", "data") if _picks_source(b, merged_ids)}
    page_ids = set(
        CMSPage.objects.select_for_update()
        .filter(pk__in=candidates)
        .order_by("route", "pk")
        .values_list("pk", flat=True)
    )
    # Another page may have added a pick while we waited. Under the merge guard, scan
    # *all* walls again. Never take an extra parent lock out of order or skip a new pick.
    guard_wall_merge(merged_ids)
    if any(_picks_source(b, merged_ids) for b in walls.exclude(page_id__in=page_ids).only("data")):
        raise SponsorWallConflict("The reviewed data changed. Another page now selects a sponsor in this merge.")
    locked = walls.filter(page_id__in=page_ids).select_for_update().order_by("pk")
    return [block for block in locked if _picks_source(block, merged_ids)]


def merge_sponsors(target: Sponsor, others, *, locked_walls=None) -> int:
    """Move the spellings and years of ``others`` to ``target`` and delete them; returns how many were merged.

    ``target`` keeps its own name, logo, website and settings, and takes a logo or website only where it has none.
    A year both list keeps ``target``'s row. Customized sponsor walls that picked a merged sponsor pick ``target``.
    MCP already locked the walls for approval verification in the same transaction.
    """
    merged = 0
    merged_ids = set()
    with transaction.atomic():
        target_years = set(target.years.values_list("year", flat=True))
        for other in others:
            if other.pk == target.pk:
                continue
            SponsorAlias.objects.filter(sponsor=other).update(sponsor=target)
            for row in SponsorYear.objects.filter(sponsor=other).exclude(year__in=target_years):
                row.sponsor = target
                row.save(update_fields=["sponsor", "updated_at"])
                target_years.add(row.year)
            if target.logo_id is None and other.logo_id is not None:
                target.logo_id = other.logo_id
            if not target.website and other.website:
                target.website = other.website
            merged_ids.add(str(other.pk))
            other.delete()
            merged += 1
        target.save()
        if merged_ids:
            walls = custom_walls_for_merge(merged_ids, lock=True) if locked_walls is None else locked_walls
            _repoint_custom_walls(walls, merged_ids, str(target.pk))
    return merged


def _repoint_custom_walls(walls, merged_ids: set, target_id: str) -> None:
    """Swap merged sponsors for ``target`` in every sponsor_custom_wall block, keeping each block's order."""
    changed_pages = set()
    for block in walls:
        repointed = []
        for sponsor_id in block.data["sponsor_ids"]:
            sponsor_id = target_id if sponsor_id in merged_ids else sponsor_id
            if sponsor_id not in repointed:
                repointed.append(sponsor_id)
        block.data["sponsor_ids"] = repointed
        # Saving (not a queryset update) clears the page's cache through the CMSBlock signals.
        block.save(update_fields=["data", "updated_at"])
        changed_pages.add(block.page_id)
    # Block saves invalidate the cache but do not advance the version used for optimistic page writes.
    CMSPage.objects.filter(pk__in=changed_pages).update(updated_at=timezone.now())
