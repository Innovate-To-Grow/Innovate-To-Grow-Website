"""Fold sponsors that are the same organization into one."""

from django.db import transaction

from apps.cms.models import Sponsor, SponsorAlias, SponsorYear


def merge_sponsors(target: Sponsor, others) -> int:
    """Move the spellings and years of ``others`` to ``target`` and delete them; returns how many were merged.

    ``target`` keeps its own name, logo, website and settings, and takes a logo or website only where it has none.
    A year both list keeps ``target``'s row.
    """
    merged = 0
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
            other.delete()
            merged += 1
        target.save()
    return merged
