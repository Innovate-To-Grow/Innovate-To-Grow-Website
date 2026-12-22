from unittest import mock

from apps.cms.models import Menu
from apps.projects.admin.semester import SemesterAdmin

from ..support import AdminToolTestCase, make_project, make_semester


class SearchRecordsTests(AdminToolTestCase):
    access_level = "read"

    def setUp(self):
        super().setUp()
        self.fall = make_semester(2025, 2, is_published=True)
        self.spring = make_semester(2025, 1)
        self.old = make_semester(2023, 2)
        self.project = make_project(self.fall, "Smart irrigation", organization="Acme")
        make_project(self.spring, "Solar drying")

    def search(self, **arguments):
        return self.ok("search_records", {"model": "projects.Semester", **arguments})

    def test_defaults_use_admin_ordering_and_list_columns(self):
        data = self.search()
        self.assertEqual(data["count"], 3)
        self.assertEqual(
            [row["pk"] for row in data["results"]], [str(self.fall.pk), str(self.spring.pk), str(self.old.pk)]
        )
        first = data["results"][0]
        self.assertEqual(first["repr"], "2025-2 Fall")
        self.assertLessEqual({"label", "year", "season", "is_published", "updated_at"}, set(first))
        self.assertIsNone(data["next_offset"])

    def test_filters_with_lookups_lists_and_booleans(self):
        self.assertEqual(self.search(filters={"is_published": True})["count"], 1)
        self.assertEqual(self.search(filters={"year__gte": 2024, "season__in": [1, 2]})["count"], 2)
        self.assertEqual(self.search(filters={"year__range": [2020, 2023]})["count"], 1)
        self.assertEqual(self.search(filters={"label__isnull": False})["count"], 3)
        self.assertEqual(self.search(filters={"label": None})["count"], 0)

    def test_filter_on_foreign_key_by_pk(self):
        data = self.ok(
            "search_records", {"model": "projects.Project", "filters": {"semester_id__in": [str(self.fall.pk)]}}
        )
        self.assertEqual([row["pk"] for row in data["results"]], [str(self.project.pk)])
        self.assertEqual(data["results"][0]["semester_id"], str(self.fall.pk))

    def test_admin_search_box(self):
        data = self.ok("search_records", {"model": "projects.Project", "query": "acme"})
        self.assertEqual(data["count"], 1)
        message = self.fails("search_records", {"model": "projects.Semester", "query": "fall"})
        self.assertIn("has no admin search", message)

    def test_search_with_duplicates_is_distinct(self):
        Menu.objects.create(name="main_nav", display_name="Main")
        with mock.patch("django.contrib.admin.ModelAdmin.get_search_results") as search:
            search.side_effect = lambda request, qs, term: (qs.filter(name__icontains=term), True)
            data = self.ok("search_records", {"model": "cms.Menu", "query": "main"})
        self.assertEqual(data["count"], 1)

    def test_ordering_fields_and_paging(self):
        data = self.search(ordering=["year", "-season"], fields=["year"], limit=2)
        self.assertEqual([row["year"] for row in data["results"]], [2023, 2025])
        self.assertEqual(set(data["results"][0]), {"pk", "repr", "year"})
        self.assertEqual(data["next_offset"], 2)
        self.assertEqual(len(self.search(ordering=["-pk"], offset=2)["results"]), 1)

    def test_no_next_offset_past_the_paging_cap(self):
        """F-22: a next_offset the offset argument would refuse is never offered; a note says to narrow instead."""
        with mock.patch("apps.mcp_server.services.tools.admin.records.search.MAX_OFFSET", 1):
            self.assertEqual(self.search(limit=1)["next_offset"], 1)  # the cap itself is still a valid offset
            last = self.search(limit=1, offset=1)
            refused = self.fails("search_records", {"model": "projects.Semester", "offset": 2})
        self.assertIsNone(last["next_offset"])
        self.assertEqual(
            last["note"],
            "Paging stops at offset 1: 1 more records match. Narrow the search with filters, query or ordering to "
            "reach them.",
        )
        self.assertIn("from 0 to 1", refused)
        self.assertNotIn("note", self.search(limit=1, offset=2))

    def test_bad_filters_are_refused(self):
        cases = {
            "secret": ({"password": "x"}, "not allowed"),
            "traversal": ({"semester__year": 2025}, "does not allow filtering"),
            "deep": ({"semester__year__gt": 2025}, "not allowed"),
            "minus": ({"-year": 2025}, "cannot start"),
            "in": ({"year__in": 2025}, "list of 1 to"),
            "range": ({"year__range": [1]}, "two values"),
            "isnull": ({"year__isnull": "yes"}, "true or false"),
            "scalar": ({"year": [2025]}, "single value"),
            "type": ({"year": "abc"}, "Invalid input"),
        }
        for name, (filters, expected) in cases.items():
            with self.subTest(name):
                model = "projects.Project" if name in ("traversal", "deep") else "projects.Semester"
                self.assertIn(expected, self.fails("search_records", {"model": model, "filters": filters}))

    def test_admin_lookup_allowed_is_asked(self):
        with mock.patch.object(SemesterAdmin, "lookup_allowed", return_value=False):
            self.assertIn(
                "does not allow filtering",
                self.fails("search_records", {"model": "projects.Semester", "filters": {"year": 1}}),
            )

    def test_bad_ordering_fields_and_limits(self):
        self.assertIn(
            "Cannot order by", self.fails("search_records", {"model": "projects.Semester", "ordering": ["year__gt"]})
        )
        self.assertIn("Cannot order by", self.fails("search_records", {"model": "projects.Semester", "ordering": [3]}))
        self.assertIn(
            "not allowed", self.fails("search_records", {"model": "projects.Semester", "fields": ["password"]})
        )
        self.assertIn("from 1 to 50", self.fails("search_records", {"model": "projects.Semester", "limit": 51}))
        self.assertIn(
            "must be a list", self.fails("search_records", {"model": "projects.Semester", "ordering": "year"})
        )
        self.assertIn("must be an object", self.fails("search_records", {"model": "projects.Semester", "filters": []}))

    def test_model_without_list_columns_falls_back_to_first_fields(self):
        with mock.patch.object(SemesterAdmin, "get_list_display", return_value=["project_count"]):
            row = self.search(limit=1)["results"][0]
        self.assertIn("id", row)

    def test_view_permission_is_required(self):
        with (
            mock.patch.object(SemesterAdmin, "has_view_permission", return_value=False),
            mock.patch.object(SemesterAdmin, "has_change_permission", return_value=False),
        ):
            self.assertIn("does not allow you to view", self.fails("search_records", {"model": "projects.Semester"}))
