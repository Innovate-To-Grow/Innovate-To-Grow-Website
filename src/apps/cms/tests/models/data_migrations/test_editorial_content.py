"""Upgrades preserve the existing public presentation and an editor's later changes."""

from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.core.cache import cache
from django.db import connection
from django.test import TestCase

from apps.cms.app_routes import APP_PAGE_ROUTES
from apps.cms.models import (
    AppPageContent,
    CMSBlock,
    CMSPage,
    EventArchive,
    EventArchiveClass,
    FooterContent,
    Menu,
    SiteSettings,
)
from apps.cms.models.content.layout.app_page_content import APP_PAGE_SECTIONS

legacy = import_module("apps.cms.migrations.0039_preserve_editorial_content")
archives = import_module("apps.cms.migrations.0041_seed_event_archives")
app_pages = import_module("apps.cms.migrations.0043_seed_app_pages")
sections = import_module("apps.cms.migrations.0046_seed_interactive_sections")
editor = SimpleNamespace(connection=connection)


class PreserveContentTests(TestCase):
    def test_materializes_block_defaults_without_overwriting_edits_and_clears_caches_on_commit(self):
        page = CMSPage.objects.create(route="/partners", title="Partners", slug="partners")
        cards = CMSBlock.objects.create(
            page=page, block_type="proposal_cards", data={"proposals": [], "problem_label": "", "open_first": False}
        )
        wall = CMSBlock.objects.create(page=page, block_type="sponsor_wall", sort_order=1, data={"heading": "Thanks"})
        keys = [
            "cms:page:/partners",
            "cms:homepage",
            "layout:data",
            "layout.footer_content.active",
            "layout.footer_content.active:v2",
        ]
        cache.set_many(dict.fromkeys(keys, "stale"))
        self.addCleanup(cache.delete_many, keys)
        with self.captureOnCommitCallbacks(execute=True):
            legacy.preserve_content(apps, editor)
            self.assertEqual(cache.get("cms:homepage"), "stale")
        self.assertEqual(cache.get_many(keys), {})
        cards.refresh_from_db()
        wall.refresh_from_db()
        self.assertEqual(cards.data["problem_label"], "")
        self.assertEqual(cards.data["expand_label"], "Read")
        self.assertFalse(cards.data["open_first"])
        self.assertEqual(wall.data, {"heading": "Thanks", "year_heading": "{year} Sponsors"})

    def test_materializes_old_menu_choice_and_footer_placement_only_once(self):
        Menu.objects.create(name="Default", display_name="A")
        main = Menu.objects.create(name="main_nav", display_name="Z")
        footer = FooterContent.objects.create(
            name="A footer",
            slug="example",
            content={"columns": [{"title": "Pages"}, {"title": "Contact", "body_html": "<p>College</p>"}]},
        )
        page = CMSPage.objects.create(route="/example", title="Contact", slug="example")
        block = CMSBlock.objects.create(page=page, block_type="contact_info", data={"items": []})
        legacy.preserve_content(apps, editor)
        footer.refresh_from_db()
        block.refresh_from_db()
        self.assertEqual(block.data["intro"], legacy.CONTACT_INTRO)
        self.assertEqual(SiteSettings.load().header_menu, main)
        self.assertEqual(
            footer.content["columns"],
            [
                {"title": "Pages"},
                {"title": "Contact", "body_html": "<p>College</p>", "show_social_links": True, "hide_title": True},
            ],
        )

        preferred = Menu.objects.create(name="main-nav", display_name="B")
        block.data["intro"] = ""
        block.save()
        footer.content["columns"][0]["show_social_links"] = True
        footer.content["columns"][1].update(hide_title=False, show_social_links=False)
        footer.save()
        expected = footer.content
        legacy.preserve_content(apps, editor)
        footer.refresh_from_db()
        block.refresh_from_db()
        self.assertEqual(footer.content, expected)
        self.assertEqual(block.data["intro"], "")
        self.assertNotEqual(SiteSettings.load().header_menu, preferred)

    def test_menu_without_standard_name_avoids_sidebar_and_inactive_entries(self):
        Menu.objects.create(name="main-nav", is_active=False)
        Menu.objects.create(name="a-sidebar")
        chosen = Menu.objects.create(name="site-links")
        legacy.preserve_content(apps, editor)
        self.assertEqual(SiteSettings.load().header_menu, chosen)

    def test_seeded_archive_counts_and_representative_schedule_survive_replay(self):
        EventArchive.objects.all().delete()
        archives.seed_archives(apps, editor)
        self.assertEqual(EventArchive.objects.filter(is_active=True).count(), 11)
        self.assertEqual(EventArchiveClass.objects.count(), 29)
        fall = EventArchive.objects.get(year=2025, season=2)
        self.assertEqual(fall.route, "/events/2025-fall")
        self.assertEqual(fall.title, "Fall 2025 Event")
        self.assertEqual(list(fall.classes.values_list("code", flat=True)), ["CAP", "CEE", "CSE"])
        self.assertEqual(fall.classes.get(code="CSE").tracks, ["Tim Berners-Lee", "Grace Hopper"])
        fall.title = "Edited"
        fall.is_active = False
        fall.save()
        fall.classes.all().delete()
        archives.seed_archives(apps, editor)
        fall.refresh_from_db()
        self.assertEqual(fall.title, "Edited")
        self.assertFalse(fall.is_active)
        self.assertFalse(fall.classes.exists())

    def test_every_interactive_route_is_seeded_and_existing_edits_are_preserved(self):
        AppPageContent.objects.all().delete()
        AppPageContent.objects.create(route="/news", title="Already edited")
        app_pages.seed_pages(apps, editor)
        self.assertEqual(
            set(AppPageContent.objects.values_list("route", flat=True)), {r["url"] for r in APP_PAGE_ROUTES}
        )
        self.assertEqual(AppPageContent.objects.get(route="/news").title, "Already edited")
        self.assertEqual(
            AppPageContent.objects.get(route="/subscribe").intro,
            "Subscribe to receive updates and announcements from {site_name}.",
        )

    def test_secondary_text_matches_each_editor_and_preserves_custom_sections(self):
        self.assertEqual(set(sections.SECTIONS), {r["url"] for r in APP_PAGE_ROUTES})
        for route, defaults in sections.SECTIONS.items():
            self.assertEqual(set(defaults), set(APP_PAGE_SECTIONS[route][1]))
        AppPageContent.objects.all().delete()
        app_pages.seed_pages(apps, editor)
        AppPageContent.objects.filter(route="/schedule").update(section_heading="Student projects")
        with self.captureOnCommitCallbacks(execute=True):
            cache.set("layout:data", "stale")
            sections.seed_sections(apps, editor)
        self.assertIsNone(cache.get("layout:data"))
        schedule = AppPageContent.objects.get(route="/schedule")
        self.assertEqual(schedule.section_heading, "Student projects")
        self.assertEqual(schedule.section_intro, "")
        news = AppPageContent.objects.get(route="/news")
        self.assertEqual(news.empty_message, "No news articles available.")
