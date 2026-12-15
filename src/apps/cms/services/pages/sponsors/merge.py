"""Fold sponsors that are the same organization into one."""

from django.db import transaction

from apps.cms.models import CMSBlock, Sponsor, SponsorAlias, SponsorYear


def merge_sponsors(target: Sponsor, others) -> int:
    """Move the spellings and years of ``others`` to ``target`` and delete them; returns how many were merged.

    ``target`` keeps its own name, logo, website and settings, and takes a logo or website only where it has none.
    A year both list keeps ``target``'s row. Customized sponsor walls that picked a merged sponsor pick ``target``.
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
        _repoint_custom_walls(merged_ids, str(target.pk))
    return merged


def _repoint_custom_walls(merged_ids: set, target_id: str) -> None:
    """Swap merged sponsors for ``target`` in every sponsor_custom_wall block, keeping each block's order."""
    if not merged_ids:
        return
    for block in CMSBlock.objects.filter(block_type="sponsor_custom_wall"):
        ids = block.data.get("sponsor_ids") if isinstance(block.data, dict) else None
        if not isinstance(ids, list) or not any(isinstance(item, str) and item in merged_ids for item in ids):
            continue
        repointed = []
        for sponsor_id in ids:
            sponsor_id = target_id if sponsor_id in merged_ids else sponsor_id
            if sponsor_id not in repointed:
                repointed.append(sponsor_id)
        block.data["sponsor_ids"] = repointed
        # Saving (not a queryset update) clears the page's cache through the CMSBlock signals.
        block.save(update_fields=["data", "updated_at"])
