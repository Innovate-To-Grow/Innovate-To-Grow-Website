from django.core.cache import cache
from django.core.files.base import ContentFile
from django.test import TestCase
from rest_framework.test import APIClient

from apps.cms.models import CMSAsset, Sponsor, SponsorYear
from apps.cms.services.pages.sponsors.wall import SPONSOR_WALL_CACHE_KEY

from .helpers import TempMediaMixin
from .test_merge_and_spellings import PNG


class SponsorWallAPITests(TempMediaMixin, TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def test_visible_sponsors_are_grouped_by_year_newest_first(self):
        logo = CMSAsset.objects.create(name="Bar logo", file=ContentFile(PNG, name="bar.png"))
        bar = Sponsor.objects.create(name="bar Farms", logo=logo, website="https://bar.example")
        acme = Sponsor.objects.create(name="Acme")
        hidden = Sponsor.objects.create(name="Hidden", is_hidden=True)
        SponsorYear.objects.create(sponsor=bar, year=2024)
        SponsorYear.objects.create(sponsor=acme, year=2024)
        SponsorYear.objects.create(sponsor=acme, year=2026)
        SponsorYear.objects.create(sponsor=acme, year=2025, is_hidden=True)
        SponsorYear.objects.create(sponsor=hidden, year=2026)

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.get("/cms/sponsors/")

        self.assertEqual(response.status_code, 200)
        years = response.data["years"]
        self.assertEqual([group["year"] for group in years], [2026, 2024])
        self.assertEqual(years[0]["sponsors"], [{"id": str(acme.pk), "name": "Acme", "logo_url": "", "website": ""}])
        self.assertEqual([sponsor["name"] for sponsor in years[1]["sponsors"]], ["Acme", "bar Farms"])
        self.assertEqual(
            years[1]["sponsors"][1],
            {"id": str(bar.pk), "name": "bar Farms", "logo_url": logo.public_url, "website": "https://bar.example"},
        )
        self.assertIn("ETag", response)

    def test_an_edit_clears_the_cached_wall(self):
        sponsor = Sponsor.objects.create(name="Acme")
        SponsorYear.objects.create(sponsor=sponsor, year=2024)
        self.assertEqual(len(self.client.get("/cms/sponsors/").data["years"]), 1)
        self.assertIsNotNone(cache.get(SPONSOR_WALL_CACHE_KEY))

        with self.captureOnCommitCallbacks(execute=True):
            sponsor.is_hidden = True
            sponsor.save()

        self.assertIsNone(cache.get(SPONSOR_WALL_CACHE_KEY))
        self.assertEqual(self.client.get("/cms/sponsors/").data["years"], [])
