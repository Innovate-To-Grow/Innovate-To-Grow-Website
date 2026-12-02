"""A sheet row the sync skips leaves no semester behind (s17-08)."""

from django.core.cache import cache
from django.test import TestCase

from apps.projects.models import PastProjectsSheetConfig, Semester
from apps.projects.services.sheet_sync import sync_past_projects
from apps.projects.tests.services.test_sheet_sync_runner import _record


class SkippedRowsLeaveNoSemesterTests(TestCase):
    def setUp(self):
        cache.clear()
        self.config = PastProjectsSheetConfig.objects.create(name="Prod", is_active=True)

    def test_rejected_rows_create_and_publish_no_semester(self):
        records = [
            _record(),
            _record(year_semester="2025-3 Summer", team="202", title="Summer project"),
            _record(year_semester="2026-1 Spring", team="203", title=""),
        ]
        stats = sync_past_projects(self.config, records=records)
        self.assertEqual((stats.projects_created, stats.rows_skipped, stats.semesters_touched), (1, 2, 1))
        self.assertFalse(Semester.objects.filter(season=3).exists())
        self.assertFalse(Semester.objects.filter(year=2026, season=1).exists())
        self.assertTrue(Semester.objects.get(year=2024, season=2).is_published)

    def test_an_existing_unpublished_semester_stays_unpublished_for_a_skipped_row(self):
        draft = Semester.objects.create(year=2026, season=1, is_published=False)
        sync_past_projects(self.config, records=[_record(), _record(year_semester="2026-1 Spring", title=" ")])
        draft.refresh_from_db()
        self.assertFalse(draft.is_published)
