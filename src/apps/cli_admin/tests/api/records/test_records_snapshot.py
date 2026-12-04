"""X-Expected-Snapshot is the JSON a read returned: sending it back unchanged must pass (s17-06)."""

import json

from apps.cli_admin.tests.helpers import CliApiTestCase, issue_token, make_staff
from apps.projects.models import Semester


def detail(pk):
    return f"/admin-api/records/projects/semester/{pk}/"


class ExpectedSnapshotTests(CliApiTestCase):
    def setUp(self):
        super().setUp()
        _, self.raw = issue_token(make_staff(email="snapshot@example.com"))
        self.semester = Semester.objects.create(year=2044, season=1)

    def read(self):
        response = self.client.get(detail(self.semester.pk), **self.auth(self.raw))
        self.assertEqual(response.status_code, 200)
        return response.data

    def patch(self, snapshot):
        header = snapshot if isinstance(snapshot, str) else json.dumps(snapshot)
        return self.client.patch(
            detail(self.semester.pk),
            {"is_published": True},
            format="json",
            HTTP_X_EXPECTED_SNAPSHOT=header,
            **self.auth(self.raw),
        )

    def test_update_with_the_record_as_read_succeeds(self):
        snapshot = self.read()
        self.assertIn("created_at", snapshot)
        self.assertEqual(self.patch(snapshot).status_code, 200)

    def test_delete_with_a_list_row_as_read_succeeds(self):
        listing = self.client.get("/admin-api/records/projects/semester/", **self.auth(self.raw))
        [row] = listing.data["results"]
        response = self.client.delete(
            detail(self.semester.pk), HTTP_X_EXPECTED_SNAPSHOT=json.dumps(row), **self.auth(self.raw)
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Semester.objects.filter(pk=self.semester.pk).exists())

    def test_a_change_since_the_read_is_409(self):
        snapshot = self.read()
        Semester.objects.filter(pk=self.semester.pk).update(year=2045)
        self.assertEqual(self.patch(snapshot).status_code, 409)
        self.semester.refresh_from_db()
        self.assertFalse(self.semester.is_published)

    def test_unknown_fields_or_a_non_object_are_400(self):
        response = self.patch({"year": 2044, "bogus": 1})
        self.assertEqual(response.status_code, 400)
        self.assertIn("bogus", response.data["detail"])
        self.assertEqual(self.patch([2044]).status_code, 400)
        self.semester.refresh_from_db()
        self.assertFalse(self.semester.is_published)
