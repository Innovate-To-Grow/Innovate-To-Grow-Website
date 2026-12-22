"""Share rows saved without an id match a published project only by a complete Year-Semester + Class + Team#."""

from django.core.cache import cache
from django.test import TestCase

from apps.projects.models import Semester
from apps.projects.services.shares.matching import _Catalog
from apps.projects.tests.api.ai_search.helpers.ai_search_helpers import create_project


class ShareRowStableKeyMatchingTests(TestCase):
    def setUp(self):
        cache.clear()
        semester = Semester.objects.create(year=2024, season=Semester.Season.FALL, is_published=True)
        self.project = create_project(semester, class_code="CAP", team_number="101")
        hidden = Semester.objects.create(year=2023, season=Semester.Season.FALL, is_published=False)
        create_project(hidden, class_code="CAP", team_number="101")

    def row(self, **overrides):
        values = {"semester_label": "2024-2 Fall", "class_code": "CAP", "team_number": "101"}
        values.update(overrides)
        return values

    def match(self, row):
        return _Catalog([row]).row_for(row)

    def test_complete_key_matches_with_flexible_spacing_and_case(self):
        for label in ("2024-2 Fall", "2024 fall", "2024   FALL"):
            with self.subTest(label=label):
                matched = self.match(self.row(semester_label=label, class_code=" CAP ", team_number=" 101 "))
                self.assertEqual(matched["id"], str(self.project.pk))
                self.assertEqual(matched["semester_label"], "2024 Fall")
                self.assertEqual(matched["catalog"], "archive")

    def test_unparseable_semester_label_matches_nothing(self):
        for label in ("Fall 2024", "2024", "", None, "24 Fall"):
            with self.subTest(label=label):
                self.assertIsNone(self.match(self.row(semester_label=label)))

    def test_missing_class_or_team_matches_nothing(self):
        for overrides in ({"class_code": ""}, {"team_number": "  "}, {"class_code": None}):
            with self.subTest(overrides=overrides):
                self.assertIsNone(self.match(self.row(**overrides)))

    def test_unpublished_semester_is_never_matched(self):
        self.assertIsNone(self.match(self.row(semester_label="2023-2 Fall")))

    def test_unknown_id_matches_nothing(self):
        self.assertIsNone(self.match({"id": "6c1a5f4e-1b7d-4a3e-9a2f-2f0b1d7c9e11"}))
