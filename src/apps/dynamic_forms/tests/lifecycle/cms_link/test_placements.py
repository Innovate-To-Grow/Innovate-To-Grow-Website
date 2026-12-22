"""resolve_placement() verifies a submission's source server-side; referencing_pages() lists where a form is placed."""

from django.core.cache import cache
from django.test import TestCase

from apps.cms.models import SiteSettings
from apps.dynamic_forms.services.cms_link.placements import (
    referencing_pages,
    referencing_pages_by_slug,
    resolve_placement,
)
from apps.dynamic_forms.services.lifecycle import publish
from apps.dynamic_forms.tests.helpers import make_form, make_page, place_form


class ResolvePlacementTests(TestCase):
    def setUp(self):
        cache.clear()
        self.form = make_form(slug="proposal")
        self.page = make_page(route="/apply", title="Apply")
        self.block = place_form(self.form, self.page, sort_order=2)

    def resolve(self, **source):
        return resolve_placement(self.form, {"kind": "page", **source})

    def test_a_published_page_with_the_block_at_that_position_resolves(self):
        placement = self.resolve(route="/apply/", sort_order=2)
        self.assertEqual(placement.kind, "page")
        self.assertEqual(placement.page, self.page)
        self.assertEqual(placement.block_id, self.block.pk)
        self.assertEqual((placement.sort_order, placement.route, placement.title), (2, "/apply", "Apply"))
        self.assertEqual(self.resolve(route="apply?ref=mail#top", sort_order=2).block_id, self.block.pk)

    def test_mismatches_do_not_resolve(self):
        other = make_form(slug="other")
        place_form(other, self.page, sort_order=3)
        draft_page = make_page(route="/draft", status="draft")
        place_form(self.form, draft_page, sort_order=0)
        cases = [
            {"route": "/apply", "sort_order": 3},
            {"route": "/apply", "sort_order": 1},
            {"route": "/elsewhere", "sort_order": 2},
            {"route": "/draft", "sort_order": 0},
            {"route": "/apply", "sort_order": "2"},
            {"route": "/apply", "sort_order": True},
            {"route": "/apply", "sort_order": 10**30},
            {"route": "/apply", "sort_order": -(10**30)},
            {"route": "/apply", "sort_order": 2.0},
            {"route": "", "sort_order": 2},
            {"route": None, "sort_order": 2},
            {"route": "/" + "a" * 200, "sort_order": 2},
        ]
        for source in cases:
            with self.subTest(source=source):
                self.assertIsNone(self.resolve(**source))

    def test_the_block_slug_is_compared_case_insensitively(self):
        self.block.data = {"form_slug": " Proposal "}
        self.block.save()
        self.assertIsNotNone(self.resolve(route="/apply", sort_order=2))

    def test_the_homepage_resolves_for_the_root_route(self):
        home = make_page(route="/home", title="Home")
        place_form(self.form, home, sort_order=0)
        settings = SiteSettings.load()
        settings.homepage_page = home
        settings.save()
        placement = self.resolve(route="/", sort_order=0)
        self.assertEqual((placement.page, placement.route), (home, "/"))
        self.assertEqual(self.resolve(route="/home", sort_order=0).page, home)

    def test_without_a_selected_homepage_the_root_page_is_used(self):
        root = make_page(route="/", title="Root")
        place_form(self.form, root, sort_order=0)
        self.assertEqual(self.resolve(route="/", sort_order=0).page, root)
        unpublished_home = make_page(route="/new-home", status="draft")
        SiteSettings.objects.update_or_create(pk=1, defaults={"homepage_page": unpublished_home})
        self.assertEqual(self.resolve(route="/", sort_order=0).page, root)

    def test_the_standalone_page_needs_the_option(self):
        placement = resolve_placement(self.form, {"kind": "standalone"})
        self.assertEqual((placement.kind, placement.route, placement.page), ("standalone", "/forms/proposal", None))
        self.assertEqual(placement.title, self.form.title)
        self.form.allow_standalone_page = False
        self.assertIsNone(resolve_placement(self.form, {"kind": "standalone"}))

    def test_standalone_snapshots_the_published_title_during_a_draft_rename(self):
        publish(self.form, actor=None, expected_revision=self.form.draft_revision)
        self.form.title = "Not published"
        self.form.save(update_fields=["title"])
        self.form.refresh_from_db()
        self.assertEqual(resolve_placement(self.form, {"kind": "standalone"}).title, "Project Proposal")
        self.assertEqual(self.resolve(route="/apply", sort_order=2).title, "Apply")

    def test_unknown_sources_do_not_resolve(self):
        for source in (None, "page", [], {}, {"kind": "widget"}):
            with self.subTest(source=source):
                self.assertIsNone(resolve_placement(self.form, source))


class ReferencingPagesTests(TestCase):
    def setUp(self):
        cache.clear()
        self.form = make_form(slug="proposal")

    def test_pages_in_any_status_are_listed_once_by_route(self):
        apply = make_page(route="/apply", title="Apply")
        place_form(self.form, apply, sort_order=0)
        place_form(self.form, apply, sort_order=1)
        draft = make_page(route="/b-draft", status="draft", title="Draft")
        place_form(self.form, draft)
        place_form(make_form(slug="other"), make_page(route="/other"))
        pages = referencing_pages(self.form)
        self.assertEqual([page["route"] for page in pages], ["/apply", "/b-draft"])
        self.assertEqual(pages[1], {"page_id": str(draft.pk), "title": "Draft", "route": "/b-draft", "status": "draft"})
        self.assertEqual(referencing_pages(make_form(slug="unused")), [])

    def test_the_grouped_lookup_covers_every_form_in_one_query(self):
        place_form(self.form, make_page(route="/apply"))
        place_form(make_form(slug="other"), make_page(route="/other"))
        broken = place_form(self.form, make_page(route="/broken"))
        broken.data = {"form_slug": None}
        broken.save()
        with self.assertNumQueries(1):
            grouped = referencing_pages_by_slug()
        self.assertEqual(set(grouped), {"proposal", "other"})
        self.assertEqual([page["route"] for page in grouped["proposal"]], ["/apply"])
