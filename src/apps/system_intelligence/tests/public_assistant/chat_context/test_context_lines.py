"""Exact line formats of the public grounding context, including sparse project rows."""

from datetime import UTC, datetime
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase

from apps.cms.models import CMSPage, NewsArticle
from apps.event.models import CurrentProject, CurrentProjectSchedule
from apps.projects.models import Project, Semester
from apps.system_intelligence.services.public_assistant.chat import context


class ContextLineTests(TestCase):
    def setUp(self):
        cache.clear()
        CMSPage.objects.all().delete()

    def test_current_project_lines_include_only_present_details(self):
        schedule = CurrentProjectSchedule.objects.create(name="", is_active=True)
        CurrentProject.objects.create(schedule=schedule, class_code="A", team_number="1", project_title="Bare")
        CurrentProject.objects.create(
            schedule=schedule,
            class_code="B",
            team_number="2",
            project_title="Full",
            team_name="Crew",
            organization="Org",
            industry="Health",
        )
        self.assertEqual(
            context._current_projects_section(),
            "CURRENT PROJECTS (this semester):\n- Bare\n- Full team Crew with Org (Health)",
        )

    def test_past_project_lines_fall_back_for_missing_title_and_organization(self):
        semester = Semester.objects.create(year=2025, season=Semester.Season.FALL, is_published=True)
        Project.objects.create(semester=semester, project_title="", class_code="A")
        Project.objects.create(semester=semester, project_title="Rover", organization="Lab", class_code="B")
        self.assertEqual(
            context._past_projects_section(),
            f"PAST PROJECTS (sample of published work):\n- Untitled project [{semester.label}]\n"
            f"- Rover [{semester.label}] with Lab",
        )

    def test_news_and_pages_lines(self):
        NewsArticle.objects.create(
            source_guid="g",
            title="Demo Day",
            source_url="https://example.com/n",
            # Noon on the site's day (the context dates news by the site's local day, s11-02).
            published_at=datetime(2026, 3, 4, 20, tzinfo=UTC),
        )
        CMSPage.objects.create(slug="about", route="/about", title="About", status="published")
        self.assertEqual(context._news_section(), "RECENT NEWS:\n- Demo Day (2026-03-04)")
        self.assertEqual(context._cms_pages_section(), "PUBLISHED PAGES (navigation):\n- About (/about)")

    def test_failed_section_is_logged_and_skipped_and_cache_is_keyed_by_cap(self):
        CMSPage.objects.create(slug="about", route="/about", title="About", status="published")
        with (
            patch("apps.cms.models.NewsArticle.objects") as articles,
            self.assertLogs(context.logger.name, level="WARNING") as logs,
        ):
            articles.order_by.side_effect = RuntimeError("db down")
            result = context.build_public_context(char_cap=100)
        self.assertEqual(result, "PUBLISHED PAGES (navigation):\n- About (/about)")
        self.assertIn("_news_section failed", logs.output[0])
        self.assertEqual(cache.get(f"{context._CONTEXT_CACHE_KEY}:100"), result)
        self.assertIsNone(cache.get(f"{context._CONTEXT_CACHE_KEY}:6000"))

    def test_uncached_build_does_not_write_the_cache(self):
        context.build_public_context(use_cache=False)
        self.assertIsNone(cache.get(f"{context._CONTEXT_CACHE_KEY}:6000"))
