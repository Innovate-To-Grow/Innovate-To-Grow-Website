"""Add the organizations of current and past projects to the sponsor wall."""

import re
from dataclasses import dataclass

from django.db import IntegrityError, transaction

from apps.cms.models import Sponsor, SponsorAlias, SponsorYear
from apps.cms.models.content.sponsors.names import PLACEHOLDER_NAMES, normalize_organization_name
from apps.event.services.current_projects import active_schedule_references
from apps.projects.models import Project

_TERM_YEAR_RE = re.compile(r"^(\d{4})-")


@dataclass(frozen=True)
class ScanResult:
    organizations: int
    sponsors_created: int
    years_added: int


def collect_project_organizations() -> dict[str, tuple[str, set[int]]]:
    """Every organization of a published past project or the live schedule: its key, a spelling and its years."""
    found: dict[str, tuple[str, set[int]]] = {}
    past = Project.objects.filter(semester__is_published=True).exclude(organization="")
    for organization, year in past.values_list("organization", "semester__year"):
        _add(found, organization, year)
    for reference in active_schedule_references():
        _add(found, reference.project.organization, _schedule_year(reference))
    return found


def scan_project_sponsors(*, organizations=None) -> ScanResult:
    """Create a sponsor for each organization no spelling matches yet, and list every sponsor under its years.

    A scan only adds: it never deletes, renames, un-hides or changes a logo, so staff edits survive every scan.
    """
    found = collect_project_organizations() if organizations is None else organizations
    created = added = 0
    with transaction.atomic():
        owners = dict(
            SponsorAlias.objects.filter(normalized_name__in=found).values_list("normalized_name", "sponsor_id")
        )
        listed = set(SponsorYear.objects.values_list("sponsor_id", "year"))
        for key, (spelling, years) in sorted(found.items()):
            sponsor_id = owners.get(key)
            if sponsor_id is None:
                sponsor_id, is_new = _new_sponsor(key, spelling)
                created += is_new
            for year in sorted(years - {None}):
                if (sponsor_id, year) not in listed:
                    SponsorYear.objects.create(sponsor_id=sponsor_id, year=year, source=SponsorYear.Source.SCAN)
                    listed.add((sponsor_id, year))
                    added += 1
    return ScanResult(organizations=len(found), sponsors_created=created, years_added=added)


def _new_sponsor(key, spelling) -> tuple:
    """A sponsor and spelling for ``key``; if another scan just created them (a double click), theirs."""
    try:
        with transaction.atomic():
            sponsor = Sponsor.objects.create(name=spelling[:200])
            SponsorAlias.objects.create(sponsor=sponsor, spelling=spelling[:255])
        return sponsor.pk, True
    except IntegrityError:
        return SponsorAlias.objects.get(normalized_name=key).sponsor_id, False


def _add(found, organization, year):
    spelling = " ".join(str(organization or "").split())
    key = normalize_organization_name(spelling)
    if not key or key in PLACEHOLDER_NAMES:
        return
    found.setdefault(key, (spelling, set()))[1].add(year)


def _schedule_year(reference) -> int | None:
    """The live schedule's year: from its term ("2026-2 Fall"), else from its event date."""
    match = _TERM_YEAR_RE.match(reference.term or "")
    if match:
        return int(match.group(1))
    event_date = reference.project.schedule.date
    return event_date.year if event_date else None
