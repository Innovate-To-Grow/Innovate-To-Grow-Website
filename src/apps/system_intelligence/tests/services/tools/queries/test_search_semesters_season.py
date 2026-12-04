"""search_semesters takes the season the way its tool definition documents it: Spring or Fall.

Semester.season stores 1 (Spring) or 2 (Fall), and the tool filtered it with ``season__icontains=<name>``, so the
documented input never matched anything.
"""

from django.core.cache import cache
from django.test import TestCase

from apps.projects.models import Semester
from apps.system_intelligence.services.query_tools.tool_modules.domains.projects import search_semesters


class SearchSemestersSeasonTests(TestCase):
    def setUp(self):
        cache.clear()
        Semester.objects.create(year=2025, season=Semester.Season.FALL, is_published=True)
        Semester.objects.create(year=2025, season=Semester.Season.SPRING, is_published=True)

    def test_a_season_name_in_any_case_finds_that_season_only(self):
        for value, stored in (("Fall", 2), ("spring", 1), (" FALL ", 2), (2, 2)):
            with self.subTest(season=value):
                result = search_semesters({"season": value, "is_published": True})
                self.assertIn("Showing 1 of 1 result(s).", result)
                self.assertIn(f'"season": {stored}', result)

    def test_an_unknown_season_is_reported(self):
        self.assertEqual(search_semesters({"season": "Winter"}), "Season must be Spring or Fall.")
