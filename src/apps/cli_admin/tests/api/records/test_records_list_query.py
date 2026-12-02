"""Record list filters and ordering as the CLI sends them: text values (s17-03) and malformed keys (s17-04)."""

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
