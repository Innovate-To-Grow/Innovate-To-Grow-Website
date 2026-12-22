"""D-9: ``cms_scan_project_sponsors``, the Sponsors list's *Scan projects* button. The same scan
(``scan_project_sponsors``) adds a sponsor for each organization of a published past project or the live schedule
that no spelling matches yet, and lists every sponsor under its project years. It reads the database only and only
adds: it never deletes, renames, un-hides or changes a logo. A rollback cannot take the additions back, as I2G Admin
cannot: a sponsor is never deleted there (a project that still names it would bring it back at the next scan), only
hidden. Like the button, it writes no admin history entries."""

from apps.cms.models import Sponsor
from apps.cms.services.pages.sponsors.scan import scan_project_sponsors

from ..core import WRITE, Tool, register
from ..sheets.common import NO_INPUTS, check_fields, require_admin

# New sponsors named in the result (the rest are counted): a first scan may add hundreds, and a result over the
# 60,000-character cap loses its structured content.
LISTED_SPONSORS = 100
NOT_UNDONE = (
    "Scanned projects for sponsors: a rollback leaves the sponsors and sponsor years the scan added (I2G Admin never "
    "deletes a sponsor; hide one there instead)."
)


def scan_sponsors(ctx, arguments: dict) -> dict:
    check_fields(arguments, ())
    require_admin(ctx, Sponsor, "add")  # as the button
    existing = set(Sponsor.objects.values_list("pk", flat=True))
    result = scan_project_sponsors()
    if result.sponsors_created or result.years_added:
        ctx.note_side_effect(NOT_UNDONE)
    sponsors = list(Sponsor.objects.exclude(pk__in=existing).order_by("name"))
    return {
        "organizations": result.organizations,
        "sponsors_created": result.sponsors_created,
        "years_added": result.years_added,
        "new_sponsors": [{"id": str(sponsor.pk), "name": sponsor.name} for sponsor in sponsors[:LISTED_SPONSORS]],
        "more_new_sponsors": max(0, len(sponsors) - LISTED_SPONSORS),
        "message": (
            f"Scanned {result.organizations} organization(s) in current and past projects: "
            f"{result.sponsors_created} new sponsor(s), {result.years_added} new sponsor year(s)."
        ),
    }


register(
    Tool(
        name="cms_scan_project_sponsors",
        title="Scan projects for sponsors",
        description=(
            "Add the organizations of current and past projects to the sponsor wall, as I2G Admin's Scan projects "
            "button on the Sponsors list does: a new sponsor for each organization no sponsor spelling matches yet, "
            "and every sponsor listed under its project years. It only adds (never deletes, renames, un-hides or "
            "changes a logo), and a rollback cannot remove what it added: hide an unwanted sponsor with "
            "update_record cms.Sponsor. New sponsors show on the public sponsor wall at once."
        ),
        handler=scan_sponsors,
        input_schema=NO_INPUTS,
        access=WRITE,
        destructive=False,
        idempotent=True,
    )
)
