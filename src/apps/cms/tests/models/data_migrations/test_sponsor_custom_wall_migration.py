import importlib

from django.apps import apps as global_apps
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.test import TestCase

from apps.cms.models import CMSAsset, CMSBlock, CMSPage, Sponsor, SponsorAlias, SponsorYear
from apps.cms.tests.cms.sponsors.helpers import TempMediaMixin
from apps.cms.tests.cms.sponsors.test_merge_and_spellings import PNG

migration = importlib.import_module("apps.cms.migrations.0036_sponsor_custom_wall")


class SponsorCustomWallMigrationTests(TempMediaMixin, TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.page = CMSPage.objects.create(slug="sponsor-years", route="/sponsor-years", title="Sponsors")
        self.acme = Sponsor.objects.create(name="Acme Labs")
        self.foo = Sponsor.objects.create(name="Foo Incorporated")
        SponsorAlias.objects.create(sponsor=self.foo, spelling="Foo, Inc.")

    def _sponsor_year_block(self, data, sort_order=0):
        return CMSBlock.objects.create(page=self.page, block_type="sponsor_year", sort_order=sort_order, data=data)

    def _convert(self, block):
        migration.convert_sponsor_year_blocks(global_apps, None)
        block.refresh_from_db()
        return block

    def test_typed_names_match_sponsor_names_and_spellings(self):
        block = self._sponsor_year_block(
            {
                "year": "2025",
                "sponsors": [
                    {"name": "FOO INC", "logo_url": "", "website": ""},
                    {"name": "acme labs!", "logo_url": "/media/acme.png"},
                    {"name": "Acme Labs"},
                    {"name": "foo, inc."},
                    {"name": "Nobody Corp"},
                    "not an object",
                ],
            }
        )

        block = self._convert(block)

        self.assertEqual(block.block_type, "sponsor_custom_wall")
        self.assertEqual(
            block.data,
            {
                "heading": "2025 Sponsors",
                "show_without_logo": True,
                # "Nobody Corp" matched no sponsor: the whole year keeps it from silently disappearing.
                "years": [2025],
                "sponsor_ids": [str(self.foo.pk), str(self.acme.pk)],
            },
        )

    def test_when_every_name_matches_only_those_sponsors_are_picked(self):
        block = self._sponsor_year_block({"year": "2025", "sponsors": [{"name": "Acme Labs"}, {"name": "Foo, Inc."}]})

        block = self._convert(block)

        self.assertEqual(block.data["years"], [])
        self.assertEqual(block.data["sponsor_ids"], [str(self.acme.pk), str(self.foo.pk)])

    def test_a_spelling_wins_over_another_sponsors_display_name(self):
        other = Sponsor.objects.create(name="Bar Co")
        SponsorAlias.objects.create(sponsor=self.acme, spelling="Bar Company")
        Sponsor.objects.filter(pk=other.pk).update(name="Bar Company")
        block = self._sponsor_year_block({"year": "2024", "sponsors": [{"name": "bar company"}]})

        block = self._convert(block)

        self.assertEqual(block.data["sponsor_ids"], [str(self.acme.pk)])

    def test_no_match_with_a_numeric_year_picks_the_whole_year(self):
        empty = self._sponsor_year_block({"year": " 2023 ", "sponsors": []})
        unmatched = self._sponsor_year_block({"year": "2022", "sponsors": [{"name": "Nobody"}]}, sort_order=1)

        migration.convert_sponsor_year_blocks(global_apps, None)

        for block, year in ((empty, 2023), (unmatched, 2022)):
            block.refresh_from_db()
            self.assertEqual(
                block.data,
                {"heading": f"{year} Sponsors", "show_without_logo": True, "years": [year], "sponsor_ids": []},
            )

    def test_a_non_numeric_or_out_of_range_year_picks_nothing(self):
        word = self._sponsor_year_block({"year": "Founding", "sponsors": []})
        old = self._sponsor_year_block({"year": "1850", "sponsors": []}, sort_order=1)
        blank = self._sponsor_year_block({"sponsors": None}, sort_order=2)

        migration.convert_sponsor_year_blocks(global_apps, None)

        for block, heading in ((word, "Founding Sponsors"), (old, "1850 Sponsors"), (blank, "")):
            block.refresh_from_db()
            self.assertEqual(block.block_type, "sponsor_custom_wall")
            self.assertEqual(block.data["heading"], heading)
            self.assertEqual((block.data["years"], block.data["sponsor_ids"]), ([], []))

    def test_converting_clears_the_page_cache(self):
        self._sponsor_year_block({"year": "2025", "sponsors": []})
        cache.set(f"cms:page:{self.page.route}", {"stale": True})
        cache.set("cms:homepage", {"stale": True})

        migration.convert_sponsor_year_blocks(global_apps, None)

        self.assertIsNone(cache.get(f"cms:page:{self.page.route}"))
        self.assertIsNone(cache.get("cms:homepage"))

    def test_nothing_to_convert_leaves_other_blocks_alone(self):
        block = CMSBlock.objects.create(page=self.page, block_type="sponsor_wall", sort_order=0, data={})

        migration.convert_sponsor_year_blocks(global_apps, None)

        block.refresh_from_db()
        self.assertEqual((block.block_type, block.data), ("sponsor_wall", {}))

    def test_reverse_restores_typed_lists_a_to_z_with_logos(self):
        logo = CMSAsset.objects.create(name="Foo logo", file=ContentFile(PNG, name="foo.png"))
        self.foo.logo = logo
        self.foo.website = "https://foo.example"
        self.foo.save()
        zed = Sponsor.objects.create(name="Zed")
        SponsorYear.objects.create(sponsor=zed, year=2024)
        SponsorYear.objects.create(sponsor=self.acme, year=2024)
        block = self._sponsor_year_block(
            {"year": "2025", "sponsors": [{"name": "Foo Inc"}, {"name": "Acme Labs"}, {"name": "Unknown"}]}
        )
        by_year = self._sponsor_year_block({"year": "2024", "sponsors": []}, sort_order=1)
        migration.convert_sponsor_year_blocks(global_apps, None)
        cache.set(f"cms:page:{self.page.route}", {"stale": True})

        migration.restore_sponsor_year_blocks(global_apps, None)

        block.refresh_from_db()
        by_year.refresh_from_db()
        self.assertEqual(block.block_type, "sponsor_year")
        self.assertEqual(
            block.data,
            {
                "year": "2025",
                "sponsors": [
                    {"name": "Acme Labs", "logo_url": "", "website": ""},
                    {"name": "Foo Incorporated", "logo_url": logo.file.url, "website": "https://foo.example"},
                ],
            },
        )
        self.assertEqual(by_year.block_type, "sponsor_year")
        self.assertEqual(by_year.data["year"], "2024")
        self.assertEqual([sponsor["name"] for sponsor in by_year.data["sponsors"]], ["Acme Labs", "Zed"])
        self.assertIsNone(cache.get(f"cms:page:{self.page.route}"))

    def test_reverse_without_a_heading_falls_back_to_sponsors(self):
        block = CMSBlock.objects.create(
            page=self.page,
            block_type="sponsor_custom_wall",
            sort_order=0,
            data={"heading": "", "years": ["2024", True], "sponsor_ids": [str(self.acme.pk), 7]},
        )

        migration.restore_sponsor_year_blocks(global_apps, None)

        block.refresh_from_db()
        self.assertEqual(
            block.data, {"year": "Sponsors", "sponsors": [{"name": "Acme Labs", "logo_url": "", "website": ""}]}
        )
