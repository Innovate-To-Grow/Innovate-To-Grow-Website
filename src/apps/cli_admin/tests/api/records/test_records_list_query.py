"""Record list filters and ordering as the CLI sends them: text values (s17-03), malformed keys (s17-04) and a total
order for pagination (s17-05)."""

from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.cli_admin.services.listing import filter_value
from apps.cli_admin.tests.helpers import CliApiTestCase, issue_token, make_staff
from apps.projects.models import Project, Semester

COLLECTION = "/admin-api/records/projects/project/"


class RecordListQueryTests(CliApiTestCase):
    def setUp(self):
        super().setUp()
        _, self.raw = issue_token(make_staff(email="listquery@example.com"))
        self.semester = Semester.objects.create(year=2025, season=1)
        for name, track in (("Alpha", None), ("Beta", 1), ("Gamma", 2)):
            Project.objects.create(semester=self.semester, project_title=f"P {name}", team_name=name, track=track)

    def get(self, *params):
        return self.client.get(COLLECTION, list(params), **self.auth(self.raw))

    def names(self, *filters):
        response = self.get(*(("filter", value) for value in filters), ("field", "team_name"))
        self.assertEqual(response.status_code, 200, response.data)
        return sorted(row["team_name"] for row in response.data["results"])

    def assert_bad_request(self, *params):
        response = self.get(*params)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(response.data["error"], "bad_request")
        return response

    def test_in_splits_on_commas(self):
        self.assertEqual(self.names("team_name__in=Alpha,Beta"), ["Alpha", "Beta"])
        count = self.get(("filter", "team_name__in=Alpha,Beta"), ("count", "1"))
        self.assertEqual(count.data["count"], 2)

    def test_isnull_reads_true_and_false(self):
        self.assertEqual(self.names("track__isnull=true"), ["Alpha"])
        self.assertEqual(self.names("track__isnull=0"), ["Beta", "Gamma"])
        self.assert_bad_request(("filter", "track__isnull=maybe"))

    def test_range_takes_two_bounds(self):
        self.assertEqual(self.names("team_name__range=A,C"), ["Alpha", "Beta"])
        self.assertEqual(self.names("track__range=1,2"), ["Beta", "Gamma"])
        self.assert_bad_request(("filter", "team_name__range=A"))
        self.assert_bad_request(("filter", "team_name__range=A,B,C"))

    def test_bad_element_values_are_400(self):
        self.assert_bad_request(("filter", "track__in=1,x"))

    def test_malformed_keys_are_400_not_500(self):
        response = self.assert_bad_request(("filter", "-team_name=Alpha"))
        self.assertIn("only reverses an ordering", response.data["detail"])
        self.assert_bad_request(("filter", "team_name__year=2020"))
        self.assert_bad_request(("order", "team_name__icontains"))
        self.assert_bad_request(("filter", "team_name__year=2020"), ("count", "1"))

    def test_other_values_pass_through(self):
        self.assertEqual(filter_value("team_name", "a,b"), "a,b")
        self.assertEqual(filter_value("team_name__icontains", "a,b"), "a,b")

    def test_ordering_always_ends_with_the_primary_key(self):
        for params in ((), (("order", "-team_name"),)):
            with CaptureQueriesContext(connection) as captured:
                self.assertEqual(self.get(*params, ("limit", "2")).status_code, 200)
            select = next(q["sql"] for q in captured.captured_queries if '"projects_project"' in q["sql"])
            order_by = select.rsplit("ORDER BY", 1)[1]
            self.assertIn('"projects_project"."id" ASC', order_by, select)

    def test_pages_of_tied_rows_neither_repeat_nor_skip(self):
        for number in range(40):
            Project.objects.create(semester=self.semester, project_title=f"Tied {number}", class_code="CAP")
        expected = set(Project.objects.values_list("id", flat=True))
        seen = []
        for offset in range(0, len(expected), 7):
            response = self.get(("field", "id"), ("limit", "7"), ("offset", str(offset)), ("order", "class_code"))
            seen.extend(row["id"] for row in response.data["results"])
        self.assertEqual(len(seen), len(set(seen)))
        self.assertEqual({str(pk) for pk in expected}, {str(pk) for pk in seen})
