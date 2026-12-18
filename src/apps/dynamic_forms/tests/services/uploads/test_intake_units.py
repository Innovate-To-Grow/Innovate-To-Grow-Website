"""Unit checks of upload intake: names, content sniffing, request size, quotas and storage failures."""

import io
import zipfile
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from apps.dynamic_forms.constants import UploadStatus
from apps.dynamic_forms.models import DynamicFormUpload
from apps.dynamic_forms.services.submissions.common.errors import FormApiError
from apps.dynamic_forms.services.uploads.intake import limits, sniff
from apps.dynamic_forms.services.uploads.intake.names import display_name
from apps.dynamic_forms.tests.api.support import FormApiTestCase, docx_bytes, upload_file
from apps.dynamic_forms.tests.helpers import question


def uploaded(name: str, content: bytes) -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content, content_type="application/octet-stream")


class NameTests(SimpleTestCase):
    def test_display_names_are_safe(self):
        cases = (
            ("C:\\Users\\kim\\Report.final.PDF", "pdf", "Report.final.pdf"),
            ("README", "txt", "README.txt"),
            ("...", "pdf", "file.pdf"),
            (None, "csv", "file.csv"),
            ("a" * 300 + ".pdf", "pdf", "a" * 116 + ".pdf"),
            ("ｆｕｌｌ\u200bwidth\t name.png", "png", "fullwidth name.png"),
        )
        for raw, extension, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(display_name(raw, extension), expected)


class SniffTests(SimpleTestCase):
    def test_office_files_need_a_real_package_of_the_claimed_kind(self):
        self.assertTrue(sniff.content_matches(uploaded("a.docx", docx_bytes()), "docx"))
        self.assertFalse(sniff.content_matches(uploaded("a.docx", b"%PDF-1.4"), "docx"))
        self.assertFalse(sniff.content_matches(uploaded("a.bin", b"anything"), "exe"))

    def test_zip_bombs_are_refused_by_their_declared_sizes(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr("word/document.xml", "<w/>")
        with patch.object(sniff, "MAX_ZIP_DECLARED_BYTES", 5):
            self.assertFalse(sniff.content_matches(uploaded("a.docx", buffer.getvalue()), "docx"))
        with patch.object(sniff, "MAX_ZIP_ENTRIES", 1):
            self.assertFalse(sniff.content_matches(uploaded("a.docx", buffer.getvalue()), "docx"))


class RequestSizeTests(SimpleTestCase):
    def test_only_a_declared_oversized_body_is_refused(self):
        for value in (None, "", "abc", "100", str(limits.MAX_REQUEST_BYTES)):
            with self.subTest(value=value):
                limits.check_request_size(value)
        with self.assertRaises(FormApiError) as caught:
            limits.check_request_size(str(limits.MAX_REQUEST_BYTES + 1))
        self.assertEqual(caught.exception.code, "file_too_large")


class QuotaTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = self.publish([question("q_file", "file_upload", "Files", config={"max_files": 10})])

    def test_a_guest_has_a_daily_byte_budget(self):
        self.assertEqual(self.upload(self.form, self.version).status_code, 201)
        with patch.object(limits, "GUEST_UPLOAD_BYTES_PER_DAY", 10):
            response = self.upload(self.form, self.version)
        self.assertEqual(response.data["code"], "upload_quota_exceeded")

    def test_a_form_has_an_hourly_cap_of_unsubmitted_files(self):
        self.assertEqual(self.upload(self.form, self.version).status_code, 201)
        with patch.object(limits, "FORM_TEMPORARY_UPLOADS_PER_HOUR", 1):
            response = self.upload(self.form, self.version)
        self.assertEqual(response.data["code"], "upload_quota_exceeded")

    def test_a_failed_save_removes_the_stored_file(self):
        with (
            patch.object(DynamicFormUpload, "save", side_effect=RuntimeError("db")),
            patch.object(self.storage, "delete", wraps=self.storage.delete) as delete,
            self.assertRaises(RuntimeError),
        ):
            self.upload(self.form, self.version, file=upload_file())
        delete.assert_called_once()
        self.assertFalse(self.storage.exists(delete.call_args.args[0]))
        self.assertFalse(DynamicFormUpload.objects.filter(status=UploadStatus.TEMPORARY).exists())
