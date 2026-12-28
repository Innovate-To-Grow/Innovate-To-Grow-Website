"""Coordinate JSON sponsor references that cannot be protected by a foreign key.

Writers share a transaction lock per picked sponsor. A merge exclusively locks the source
IDs from its final scan until commit, including when no wall picked them at preview time.
Never wait here while holding a page another writer may need. A hash collision only asks
the second writer to retry. SQLite serializes writes without PostgreSQL advisory locks.
"""

from django.core.exceptions import ValidationError
from django.db import connection

_WALL_PICKS = 0x49324757  # I2GW, the first half of the two-int advisory lock key.


class SponsorWallConflict(ValidationError):
    """A concurrent save or merge needs a fresh read."""


def guard_wall_write(blocks):
    """Protect individual saves and the editor's bulk_create path for the enclosing transaction."""
    if connection.vendor != "postgresql":
        return
    picks = set()
    for block in blocks:
        if block.block_type == "sponsor_custom_wall" and isinstance(block.data, dict):
            ids = block.data.get("sponsor_ids")
            if isinstance(ids, list):
                picks.update(item for item in ids if isinstance(item, str))
    if not picks:
        return
    # Bound the lock count to real sponsors. Missing IDs retain the editor's existing warning.
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT bool_and(pg_try_advisory_xact_lock_shared(%s, hashtext(id::text))) "
            "FROM cms_sponsor WHERE id::text = ANY(%s::text[])",
            [_WALL_PICKS, sorted(picks)],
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
