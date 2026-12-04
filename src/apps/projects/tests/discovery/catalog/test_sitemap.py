"""Archive project sitemap entries: published projects only, newest term first, each with its last change."""

from django.core.cache import cache
from django.test import TestCase

from apps.projects.models import Semester
from apps.projects.services.catalog.sitemap import archive_project_sitemap_entries
from apps.projects.tests.api.ai_search.helpers.ai_search_helpers import create_project


class ArchiveProjectSitemapTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_only_published_projects_are_listed_newest_term_first(self):
        older = Semester.objects.create(year=2023, season=Semester.Season.FALL, is_published=True)
        newer = Semester.objects.create(year=2024, season=Semester.Season.SPRING, is_published=True)
        hidden = Semester.objects.create(year=2025, season=Semester.Season.SPRING, is_published=False)
        old_project = create_project(older, class_code="CAP", team_number="1")
        team_b = create_project(newer, class_code="CSE", team_number="2")
        team_a = create_project(newer, class_code="CAP", team_number="9")
        create_project(hidden, class_code="CAP", team_number="1")

        entries = archive_project_sitemap_entries()

        self.assertEqual(
            [path for path, _updated in entries],
            [f"/past-projects/project/{project.pk}" for project in (team_a, team_b, old_project)],
        )
        self.assertEqual(entries[0][1], team_a.updated_at)

    def test_no_published_projects_gives_no_entries(self):
        self.assertEqual(archive_project_sitemap_entries(), [])
