"""D-9: ``cms_scan_project_sponsors``, the Sponsors list's *Scan projects* button. The same scan
(``scan_project_sponsors``) adds a sponsor for each organization of a published past project or the live schedule
that no spelling matches yet, and lists every sponsor under its project years. It reads the database only and only
adds: it never deletes, renames, un-hides or changes a logo. A rollback cannot take the additions back, as I2G Admin
cannot: a sponsor is never deleted there (a project that still names it would bring it back at the next scan), only
hidden. Like the button, it writes no admin history entries."""

from apps.cms.models import Sponsor, SponsorAlias, SponsorYear
from apps.cms.services.pages.sponsors.scan import collect_project_organizations, scan_project_sponsors

from ..core import APPROVAL_NOTE, FULL, Tool, register
from ..sheets.common import NO_INPUTS, check_fields, require_admin

# New sponsors named in the result (the rest are counted): a first scan may add hundreds, and a result over the
# 60,000-character cap loses its structured content.
LISTED_SPONSORS = 100
NOT_UNDONE = (
    "Scanned projects for sponsors: a rollback leaves the sponsors and sponsor years the scan added (I2G Admin never "
    "deletes a sponsor; hide one there instead)."
)


def _organizations(ctx, arguments):
    check_fields(arguments, ())
    require_admin(ctx, Sponsor, "add")  # as the button
    found = collect_project_organizations()
    organizations = {key: (name, sorted(y for y in years if y is not None)) for key, (name, years) in found.items()}
    aliases = SponsorAlias.objects.filter(normalized_name__in=found).order_by("pk")
    years = SponsorYear.objects.filter(sponsor_id__in=aliases.values("sponsor_id")).order_by("pk")
    ctx.bind_rows([*aliases, *years], organizations=organizations)
    return found, organizations


def preview_scan(ctx, arguments):
    _, organizations = _organizations(ctx, arguments)
    return {"count": len(organizations), "organizations_and_years": list(organizations.values())}


def scan_sponsors(ctx, arguments: dict) -> dict:
    organizations, _ = _organizations(ctx, arguments)
    existing = set(Sponsor.objects.values_list("pk", flat=True))
    result = scan_project_sponsors(organizations=organizations)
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
            "update_record cms.Sponsor. New sponsors show on the public sponsor wall at once." + APPROVAL_NOTE
        ),
        handler=scan_sponsors,
        input_schema=NO_INPUTS,
        access=FULL,
        preview=preview_scan,
        approval_reason="Adds sponsors and years to the public wall. New sponsors cannot be deleted in I2G Admin.",
    )
)
