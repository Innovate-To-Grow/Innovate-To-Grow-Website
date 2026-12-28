from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.test import TestCase

from apps.cms.models import CMSAsset, CMSBlock, CMSPage, Sponsor, SponsorAlias, SponsorYear
from apps.cms.services.pages.sponsors.merge import merge_sponsors

from .helpers import TempMediaMixin

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


class MergeSponsorsTests(TempMediaMixin, TestCase):
    def setUp(self):
        cache.clear()
        self.logo = CMSAsset.objects.create(name="Bar logo", file=ContentFile(PNG, name="bar.png"))
        self.keep = Sponsor.objects.create(name="Foo Inc")
        SponsorAlias.objects.create(sponsor=self.keep, spelling="Foo Inc")
        SponsorYear.objects.create(sponsor=self.keep, year=2024, is_hidden=True)
        self.other = Sponsor.objects.create(name="Foo Incorporated", logo=self.logo, website="https://foo.example")
        SponsorAlias.objects.create(sponsor=self.other, spelling="Foo Incorporated")
        SponsorYear.objects.create(sponsor=self.other, year=2024)
        SponsorYear.objects.create(sponsor=self.other, year=2025)

    def test_spellings_and_years_move_to_the_kept_sponsor(self):
        merged = merge_sponsors(self.keep, [self.keep, self.other])

        self.keep.refresh_from_db()
        self.assertEqual(merged, 1)
        self.assertFalse(Sponsor.objects.filter(pk=self.other.pk).exists())
        self.assertEqual(sorted(self.keep.aliases.values_list("spelling", flat=True)), ["Foo Inc", "Foo Incorporated"])
        self.assertEqual(sorted(self.keep.years.values_list("year", "is_hidden")), [(2024, True), (2025, False)])
        self.assertEqual((self.keep.logo, self.keep.website), (self.logo, "https://foo.example"))

    def test_the_kept_sponsor_keeps_its_own_logo_and_website(self):
        own = CMSAsset.objects.create(name="Foo logo", file=ContentFile(PNG, name="foo.png"))
        self.keep.logo = own
        self.keep.website = "https://keep.example"
        self.keep.save()

        merge_sponsors(self.keep, [self.other])

        self.keep.refresh_from_db()
        self.assertEqual((self.keep.logo, self.keep.website), (own, "https://keep.example"))


class MergeRepointsCustomWallsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.keep = Sponsor.objects.create(name="Foo Inc")
        self.other = Sponsor.objects.create(name="Foo Incorporated")
        self.third = Sponsor.objects.create(name="Bar")
        self.page = CMSPage.objects.create(slug="sponsors-merge", route="/sponsors-merge", title="Sponsors")

    def _block(self, data, *, block_type="sponsor_custom_wall", sort_order=0):
        return CMSBlock.objects.create(page=self.page, block_type=block_type, sort_order=sort_order, data=data)

    def test_a_block_picking_a_merged_sponsor_picks_the_kept_one_in_place(self):
        block = self._block({"heading": "Picked", "sponsor_ids": [str(self.third.pk), str(self.other.pk)]})
        version = self.page.updated_at

        merge_sponsors(self.keep, [self.other])

        self.page.refresh_from_db()
        self.assertGreater(self.page.updated_at, version)
        block.refresh_from_db()
        self.assertEqual(block.data["sponsor_ids"], [str(self.third.pk), str(self.keep.pk)])
        self.assertEqual(block.data["heading"], "Picked")

    def test_no_duplicate_when_the_block_already_picked_the_kept_sponsor(self):
        block = self._block(
            {"sponsor_ids": [str(self.other.pk), str(self.third.pk), str(self.keep.pk)], "years": [2024]}
        )

        merge_sponsors(self.keep, [self.other])

        block.refresh_from_db()
        self.assertEqual(block.data["sponsor_ids"], [str(self.keep.pk), str(self.third.pk)])
        self.assertEqual(block.data["years"], [2024])

    def test_blocks_not_picking_a_merged_sponsor_are_untouched(self):
        untouched = self._block({"sponsor_ids": [str(self.third.pk)]})
        no_ids = self._block({"years": [2024]}, sort_order=1)
        other_type = self._block({"heading": "All"}, block_type="sponsor_wall", sort_order=2)
        before = {block.pk: (block.data, block.updated_at) for block in (untouched, no_ids, other_type)}
        version = self.page.updated_at

        merge_sponsors(self.keep, [self.other])

        self.page.refresh_from_db()
        self.assertEqual(self.page.updated_at, version)
        for block in (untouched, no_ids, other_type):
            block.refresh_from_db()
            self.assertEqual((block.data, block.updated_at), before[block.pk])

    def test_repointing_clears_the_page_cache(self):
        self._block({"sponsor_ids": [str(self.other.pk)]})
        cache.set(f"cms:page:{self.page.route}", {"stale": True})

        with self.captureOnCommitCallbacks(execute=True):
            merge_sponsors(self.keep, [self.other])

        self.assertIsNone(cache.get(f"cms:page:{self.page.route}"))


class SponsorAliasTests(TestCase):
    def test_a_spelling_that_matches_another_sponsor_is_rejected(self):
        first = Sponsor.objects.create(name="Foo")
        SponsorAlias.objects.create(sponsor=first, spelling="Foo, Inc.")
        duplicate = SponsorAlias(sponsor=Sponsor.objects.create(name="Other"), spelling="foo inc")

        with self.assertRaises(ValidationError) as caught:
            duplicate.full_clean()
        self.assertIn('under sponsor "Foo"', str(caught.exception))

    def test_a_spelling_needs_a_letter_or_digit(self):
        with self.assertRaises(ValidationError):
            SponsorAlias(sponsor=Sponsor.objects.create(name="Foo"), spelling="--").full_clean()

    def test_the_matching_key_follows_the_spelling(self):
        alias = SponsorAlias.objects.create(sponsor=Sponsor.objects.create(name="Foo"), spelling="Foo, Inc.")
        self.assertEqual(alias.normalized_name, "foo inc")

    def test_a_sponsor_website_must_be_http(self):
        with self.assertRaises(ValidationError):
            Sponsor(name="Foo", website="javascript:alert(1)").full_clean()
