from django.core.cache import cache
from django.test import TestCase

from apps.cms.models import Sponsor, SponsorAlias, SponsorYear
from apps.cms.models.content.sponsors.names import normalize_organization_name
from apps.cms.services.pages.sponsors.scan import scan_project_sponsors

from .helpers import current_project, past_project


class NormalizeOrganizationNameTests(TestCase):
    def test_case_punctuation_and_spacing_are_ignored(self):
        self.assertEqual(normalize_organization_name("  Foo, Inc. "), "foo inc")
        self.assertEqual(normalize_organization_name("FOO   inc"), "foo inc")
        self.assertEqual(normalize_organization_name("A&B Farms"), "a and b farms")
        self.assertEqual(normalize_organization_name("N/A"), "n a")
        self.assertEqual(normalize_organization_name(None), "")

    def test_the_key_fits_its_column_even_when_and_lengthens_it(self):
        self.assertEqual(len(normalize_organization_name("A & " * 63 + "B")), 255)


class ScanProjectSponsorsTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_past_and_current_organizations_become_sponsors_under_their_years(self):
        past_project("Foo, Inc.", year=2023, team="1")
        past_project("foo inc", year=2024, team="2")
        current_project("Bar Farms")

        result = scan_project_sponsors()

        self.assertEqual((result.organizations, result.sponsors_created, result.years_added), (2, 2, 3))
        foo = Sponsor.objects.get(aliases__normalized_name="foo inc")
        self.assertEqual(sorted(foo.years.values_list("year", flat=True)), [2023, 2024])
        bar = Sponsor.objects.get(name="Bar Farms")
        self.assertEqual(list(bar.years.values_list("year", "source")), [(2026, SponsorYear.Source.SCAN)])

    def test_unpublished_semesters_inactive_schedules_and_placeholders_are_skipped(self):
        past_project("Hidden Co", published=False)
        past_project("TBD", team="2")
        past_project("N/A", team="3")
        current_project("Old Schedule Co", active=False)

        result = scan_project_sponsors()

        self.assertEqual(result.organizations, 0)
        self.assertFalse(Sponsor.objects.exists())

    def test_a_rescan_keeps_staff_edits_and_only_adds(self):
        past_project("Foo Inc", year=2023)
        scan_project_sponsors()
        foo = Sponsor.objects.get()
        foo.name = "Foo Incorporated"
        foo.is_hidden = True
        foo.save()
        foo.years.update(is_hidden=True)
        past_project("FOO INC.", year=2025, team="9")

        result = scan_project_sponsors()

        foo.refresh_from_db()
        self.assertEqual((result.sponsors_created, result.years_added), (0, 1))
        self.assertEqual((foo.name, foo.is_hidden), ("Foo Incorporated", True))
        self.assertTrue(foo.years.get(year=2023).is_hidden)
        self.assertEqual(SponsorAlias.objects.count(), 1)

    def test_a_spelling_added_by_hand_routes_a_variant_to_its_sponsor(self):
        sponsor = Sponsor.objects.create(name="University of California, Merced")
        SponsorAlias.objects.create(sponsor=sponsor, spelling="UC Merced")
        past_project("UC  Merced", year=2022)

        result = scan_project_sponsors()

        self.assertEqual(result.sponsors_created, 0)
        self.assertEqual(list(sponsor.years.values_list("year", flat=True)), [2022])

    def test_the_schedule_date_gives_the_current_year_when_no_slot_names_a_term(self):
        current_project("Late Co", date=None)

        result = scan_project_sponsors()

        self.assertEqual((result.sponsors_created, result.years_added), (1, 0))
