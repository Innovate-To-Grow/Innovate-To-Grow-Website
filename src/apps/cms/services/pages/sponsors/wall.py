"""The public sponsor wall: visible sponsors, grouped by year."""

from collections import defaultdict

from django.core.cache import cache
from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.cms.models import CMSAsset, Sponsor, SponsorYear

# v2: sponsors carry their id (a sponsor_custom_wall block picks sponsors by id).
SPONSOR_WALL_CACHE_KEY = "cms:sponsor-wall:v2"
SPONSOR_WALL_CACHE_TIMEOUT = 300


def build_sponsor_wall() -> dict:
    """``{"years": [{"year", "sponsors": [{"id", "name", "logo_url", "website"}]}]}``, newest year first, names A-Z."""
    rows = SponsorYear.objects.filter(is_hidden=False, sponsor__is_hidden=False).select_related(
        "sponsor", "sponsor__logo"
    )
    groups = defaultdict(list)
    for row in rows:
        sponsor = row.sponsor
        logo_url = sponsor.logo.public_url if sponsor.logo else ""
        groups[row.year].append(
            {"id": str(sponsor.pk), "name": sponsor.name, "logo_url": logo_url, "website": sponsor.website}
        )
    return {
        "years": [
            {"year": year, "sponsors": sorted(sponsors, key=lambda item: (item["name"].casefold(), item["name"]))}
            for year, sponsors in sorted(groups.items(), reverse=True)
        ]
    }


def get_sponsor_wall() -> dict:
    data = cache.get(SPONSOR_WALL_CACHE_KEY)
    if data is None:
        data = build_sponsor_wall()
        cache.set(SPONSOR_WALL_CACHE_KEY, data, SPONSOR_WALL_CACHE_TIMEOUT)
    return data


@receiver([post_save, post_delete], sender=Sponsor)
@receiver([post_save, post_delete], sender=SponsorYear)
@receiver([post_save, post_delete], sender=CMSAsset)
def invalidate_sponsor_wall(**kwargs):
    # A logo is a CMS asset: replacing its file changes the wall too.
    transaction.on_commit(lambda: cache.delete(SPONSOR_WALL_CACHE_KEY))
