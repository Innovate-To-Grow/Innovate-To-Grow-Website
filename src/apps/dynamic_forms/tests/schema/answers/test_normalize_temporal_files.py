from django.test import SimpleTestCase

from apps.dynamic_forms.tests.schema.support.factories import AnswerAssertions, normalized

UPLOAD_A = "6f1c2a2e-1111-4a4a-8888-000000000001"
UPLOAD_B = "6f1c2a2e-1111-4a4a-8888-000000000002"


class TemporalAnswerTests(AnswerAssertions, SimpleTestCase):
    def test_dates(self):
        item = normalized("date", config={"min_date": "2026-01-01", "max_date": "2026-12-31"})
        self.assertEqual(self.value(item, " 2026-06-15 "), "2026-06-15")
        self.assertEqual(self.messages(item, "2025-12-31"), ["Choose a date on or after 2026-01-01."])
        self.assertEqual(self.messages(item, "2027-01-01"), ["Choose a date on or before 2026-12-31."])
        for raw in ("06/15/2026", "2026-02-30", 20260615):
            with self.subTest(raw=raw):
                self.assertEqual(self.messages(item, raw), ["Enter a valid date (YYYY-MM-DD)."])
        self.assertEqual(self.value(normalized("date"), "1999-01-01"), "1999-01-01")

    def test_times(self):
        item = normalized("time", config={"min_time": "09:00", "max_time": "17:00"})
        self.assertEqual(self.value(item, "09:00"), "09:00")
        self.assertEqual(self.messages(item, "08:59"), ["Choose a time on or after 09:00."])
        self.assertEqual(self.messages(item, "17:01"), ["Choose a time on or before 17:00."])
        self.assertEqual(self.messages(item, "5pm"), ["Enter a valid time (HH:MM, 24-hour)."])

    def test_datetimes(self):
        item = normalized("datetime", config={"min_datetime": "2026-01-01T08:00", "max_datetime": "2026-01-02T08:00"})
        self.assertEqual(self.value(item, "2026-01-01T08:00"), "2026-01-01T08:00")
        self.assertEqual(
            self.messages(item, "2026-01-01T07:59"), ["Choose a date and time on or after 2026-01-01 08:00."]
        )
        self.assertEqual(
            self.messages(item, "2026-01-02T08:01"), ["Choose a date and time on or before 2026-01-02 08:00."]
        )
        self.assertEqual(
            self.messages(item, "2026-01-01T08:00:00Z"), ["Enter a valid date and time (YYYY-MM-DDTHH:MM)."]
        )


class FileUploadAnswerTests(AnswerAssertions, SimpleTestCase):
    def test_upload_ids_are_canonical_uuids(self):
        item = normalized("file_upload", config={"max_files": 2})
        self.assertEqual(self.value(item, [UPLOAD_A.upper(), UPLOAD_B]), [UPLOAD_A, UPLOAD_B])
        self.assertIsNone(self.value(item, []))

    def test_invalid_upload_references(self):
        item = normalized("file_upload", config={"max_files": 2})
        self.assertEqual(self.messages(item, UPLOAD_A), ["Upload files using the form."])
        self.assertEqual(self.messages(item, [{"id": UPLOAD_A}]), ["Upload files using the form."])
        self.assertEqual(
            self.messages(item, ["../../etc/passwd"]),
            ["One of the attached files is not valid. Remove it and upload it again."],
        )
        self.assertEqual(self.messages(item, [UPLOAD_A, UPLOAD_A.upper()]), ["Each file can be attached only once."])

    def test_file_count_limit(self):
        single = normalized("file_upload")
        self.assertEqual(self.messages(single, [UPLOAD_A, UPLOAD_B]), ["Attach only one file."])
        three = [UPLOAD_A, UPLOAD_B, "6f1c2a2e-1111-4a4a-8888-000000000003"]
        self.assertEqual(
            self.messages(normalized("file_upload", config={"max_files": 2}), three), ["Attach no more than 2 files."]
        )
