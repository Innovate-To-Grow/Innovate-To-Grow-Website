"""A sync collapses duplicate sheet projects for one Year-Semester + Class + Team# to the oldest row."""

from django.core.cache import cache
from django.test import TestCase

from apps.projects.models import PastProjectsSheetConfig, Project, Semester
from apps.projects.services.sheet_sync import sync_past_projects
from apps.projects.tests.services.test_sheet_sync_runner import _record


class SheetSyncDuplicateRowsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.config = PastProjectsSheetConfig.objects.create(name="Prod", is_active=True)
        self.semester = Semester.objects.create(year=2024, season=2, is_published=True)

    def sheet_project(self, title):
        return Project.objects.create(
            semester=self.semester,
            source=Project.Source.SHEET,
            class_code="CSE",
            team_number="101",
            project_title=title,
        )

    def test_duplicate_sheet_rows_are_removed_and_the_survivor_is_updated(self):
        first, second = sorted([self.sheet_project("Copy A"), self.sheet_project("Copy B")], key=lambda p: p.pk)
        manual = Project.objects.create(
            semester=self.semester, source=Project.Source.MANUAL, class_code="CSE", team_number="101"
        )

        stats = sync_past_projects(self.config, records=[_record(title="Smart App")])

        self.assertEqual(stats.projects_deleted, 1)
        self.assertEqual(stats.projects_created, 0)
        self.assertEqual(stats.projects_updated, 1)
        self.assertFalse(Project.objects.filter(pk=second.pk).exists())
        first.refresh_from_db()
        self.assertEqual(first.project_title, "Smart App")
        self.assertTrue(Project.objects.filter(pk=manual.pk).exists())
