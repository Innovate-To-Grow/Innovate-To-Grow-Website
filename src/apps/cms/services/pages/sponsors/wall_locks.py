"""Coordinate JSON sponsor references that cannot be protected by a foreign key.

Writers share a transaction lock per picked sponsor. A merge exclusively locks the source
IDs from its final scan until commit, including when no wall picked them at preview time.
Never wait here while holding a page another writer may need. A hash collision only asks
the second writer to retry. SQLite serializes writes without PostgreSQL advisory locks.
"""

from django.core.exceptions import ValidationError
from django.db import connection

from apps.cms.models import Sponsor
from apps.cms.services.embed.block_refs import as_uuid

_WALL_PICKS = 0x49324757  # I2GW, the first half of the two-int advisory lock key.


class SponsorWallConflict(ValidationError):
    """A concurrent save or merge needs a fresh read."""


def guard_wall_write(blocks, *, require_existing=False):
    """Hold picks through commit. Copies and rollbacks must also reject stale, previously read IDs."""
    if connection.vendor != "postgresql" and not require_existing:
        return
    picks = set()
    for block in blocks:
        if block.block_type == "sponsor_custom_wall" and isinstance(block.data, dict):
            ids = block.data.get("sponsor_ids")
            if isinstance(ids, list):
                picks.update(as_uuid(item) for item in ids)
    if not picks:
        return
    if connection.vendor == "postgresql":
        _lock_picks(picks)
    # A merge could have committed between reading a snapshot and acquiring the shared
    # locks, even during the lock query. Check again in a fresh statement under those locks.
    if require_existing and (None in picks or Sponsor.objects.filter(pk__in=picks).count() != len(picks)):
        raise SponsorWallConflict(
            "A selected sponsor no longer exists. Reload the page and check its sponsor selections."
        )


def _lock_picks(picks):
    # Bound the lock count to real sponsors. Ordinary edits retain the editor's missing-ID warning.
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT bool_and(pg_try_advisory_xact_lock_shared(%s, hashtext(id::text))) "
            "FROM cms_sponsor WHERE id::text = ANY(%s::text[])",
            [_WALL_PICKS, sorted(str(pk) for pk in picks if pk is not None)],
        )
        if cursor.fetchone()[0] is False:
            raise SponsorWallConflict("Sponsors are being merged. Reload the page and check its sponsor selections.")


def guard_wall_merge(merged_ids: set[str]):
    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT bool_and(pg_try_advisory_xact_lock(%s, hashtext(sponsor_id))) "
            "FROM unnest(%s::text[]) AS picks(sponsor_id)",
            [_WALL_PICKS, sorted(merged_ids)],
        )
        if cursor.fetchone()[0] is False:
            raise SponsorWallConflict("Sponsor walls are being edited.")
