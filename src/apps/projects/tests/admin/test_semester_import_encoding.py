"""Semester CSV import: a non-UTF-8 file and a season other than Spring/Fall are reported, not a 500 (s17-09)."""

from io import BytesIO

from django.contrib.messages import get_messages
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.event.tests.helpers import make_superuser
from apps.projects.models import Project, Semester
from apps.projects.services.catalog.csv_import import _parse_semester, import_projects_from_csv

HEADER = "Year-Semester,ClassCode,Team#,TeamName,ProjectTitle,Organization,Industry,Col7,Abstract,StudentNames"
ROW = "2025-1 Spring,CAP,1,Team José,Café App,Org,Software,,An abstract,José Núñez"


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class CsvImportEncodingTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_a_cp1252_file_imports_nothing_and_says_why(self):
        result = import_projects_from_csv(BytesIO(f"{HEADER}\n{ROW}".encode("cp1252")))
        self.assertEqual((result.created, result.skipped), (0, 0))
        self.assertIn("not a UTF-8 CSV", result.errors[0])
        self.assertFalse(Project.objects.exists())

    def test_the_admin_upload_reports_it_instead_of_a_500(self):
        self.client.force_login(make_superuser(email="importer@example.com"))
        upload = SimpleUploadedFile("projects.csv", f"{HEADER}\n{ROW}".encode("cp1252"), content_type="text/csv")
        response = self.client.post(reverse("admin:projects_import_csv"), {"csv_file": upload})
        self.assertEqual(response.status_code, 302)
        shown = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertTrue(any("not a UTF-8 CSV" in message for message in shown), shown)

    def test_a_season_other_than_spring_or_fall_is_an_error(self):
        self.assertIsNone(_parse_semester("2025-3 Summer"))
        result = import_projects_from_csv(
            BytesIO(f"{HEADER}\n{ROW.replace('2025-1 Spring', '2025-3 Summer')}".encode())
        )
        self.assertEqual(result.created, 0)
        self.assertIn("'2025-3 Summer'", result.errors[0])
        self.assertFalse(Semester.objects.filter(season=3).exists())

    def test_a_utf8_file_still_imports(self):
        result = import_projects_from_csv(BytesIO(f"{HEADER}\n{ROW}".encode("utf-8-sig")))
        self.assertEqual(result.created, 1)
        self.assertEqual(Project.objects.get().student_names, "José Núñez")
