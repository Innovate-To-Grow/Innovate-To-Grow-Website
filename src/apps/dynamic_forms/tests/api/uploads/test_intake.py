"""``POST /dynamic-forms/<slug>/uploads/``: allowed, oversized, disallowed and spoofed files, counts and quotas."""

import json
from datetime import timedelta

from django.utils import timezone

from apps.dynamic_forms.constants import TEMPORARY_UPLOAD_TTL, UploadStatus
from apps.dynamic_forms.models import DynamicFormUpload
from apps.dynamic_forms.tests.api.support import (
    FormApiTestCase,
    docx_bytes,
    jpeg_bytes,
    png_bytes,
    upload_file,
    xlsx_bytes,
    zip_bytes,
)
from apps.dynamic_forms.tests.helpers import question

MB = 1024 * 1024


def file_question(item_id="q_file", **config) -> dict:
    return question(item_id, "file_upload", "Attachments", config=config)


class UploadIntakeTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        items = [file_question(allowed_types=["pdf", "docx", "xlsx", "png", "jpeg", "txt", "csv"], max_files=10)]
        self.form, self.version = self.publish(items)

    def test_an_allowed_file_is_stored_privately_under_a_generated_key(self):
        response = self.upload(self.form, self.version, file=upload_file("../../My Proposal‮.PDF"))

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(set(response.data), {"id", "name", "size", "content_type", "expires_at", "scan_status"})
        self.assertEqual(response.data["name"], "My Proposal.pdf")
        self.assertEqual(response.data["content_type"], "application/pdf")
        self.assertEqual(response.data["scan_status"], "not_scanned")
        upload = DynamicFormUpload.objects.get(pk=response.data["id"])
        self.assertEqual(upload.status, UploadStatus.TEMPORARY)
        self.assertEqual(upload.file.name, f"dynamic_forms/uploads/{self.form.pk}/{upload.pk}/file.pdf")
        self.assertTrue(self.storage.exists(upload.file.name))
        self.assertEqual(len(upload.sha256), 64)
        self.assertIsNone(upload.member)
        self.assertTrue(upload.guest_ref)
        self.assertAlmostEqual(upload.expires_at, timezone.now() + TEMPORARY_UPLOAD_TTL, delta=timedelta(minutes=1))
        body = json.dumps(response.data)
        self.assertNotIn("dynamic_forms/uploads", body)
        self.assertNotIn("http", body)

    def test_office_images_and_text_files_are_recognized(self):
        cases = (
            ("Plan.docx", docx_bytes(), "docx"),
            ("Budget.xlsx", xlsx_bytes(), "xlsx"),
            ("Logo.png", png_bytes(), "png"),
            ("Photo.JPG", jpeg_bytes(), "jpeg"),
            ("Notes.txt", "Café notes\n".encode(), "txt"),
            ("Data.csv", b"a,b\n1,2\n", "csv"),
        )
        for name, content, extension in cases:
            with self.subTest(name=name):
                response = self.upload(self.form, self.version, file=upload_file(name, content))
                self.assertEqual(response.status_code, 201, response.data)
                self.assertEqual(DynamicFormUpload.objects.get(pk=response.data["id"]).extension, extension)

    def test_disallowed_and_spoofed_files_are_refused(self):
        cases = (
            ("run.exe", b"MZ\x90\x00"),
            ("noextension", b"%PDF-1.4"),
            ("fake.pdf", png_bytes()),
            ("fake.png", b"%PDF-1.4 not a png"),
            ("fake.docx", xlsx_bytes()),
            ("fake.xlsx", zip_bytes(["xl/workbook.xml"])),
            ("broken.docx", b"PK\x03\x04 not really a zip"),
            ("binary.txt", b"abc\x00def"),
            ("latin1.csv", b"caf\xe9"),
            ("empty.pdf", b""),
        )
        for name, content in cases:
            with self.subTest(name=name):
                response = self.upload(self.form, self.version, file=upload_file(name, content))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data["code"], "invalid_file")
        self.assertFalse(DynamicFormUpload.objects.exists())

    def test_a_type_the_question_does_not_allow_is_refused(self):
        form, version = self.publish([file_question(allowed_types=["pdf"])])
        response = self.upload(form, version, file=upload_file("Logo.png", png_bytes()))
        self.assertEqual(response.data["code"], "invalid_file")
        self.assertIn("PDF", response.data["detail"])

    def test_oversized_files_and_requests_are_refused(self):
        form, version = self.publish([file_question(max_file_size_mb=1)])
        response = self.upload(form, version, file=upload_file("Big.pdf", b"%PDF-" + b"0" * MB))
        self.assertEqual((response.status_code, response.data["code"]), (400, "file_too_large"))
        huge = self.client.post(
            self.url(form, "uploads/"), {"version_id": str(version.pk)}, format="multipart", CONTENT_LENGTH=str(30 * MB)
        )
        self.assertEqual((huge.status_code, huge.data["code"]), (400, "file_too_large"))

    def test_file_count_and_form_total_limits(self):
        form, version = self.publish([file_question(max_files=1)], settings={"max_total_upload_mb": 1})
        ids = [self.upload(form, version).data["id"] for _ in range(3)]
        # Twice max_files temporary uploads are kept per question; a newer one replaces the oldest (tests/api/hardening).
        statuses = {str(pk): status for pk, status in DynamicFormUpload.objects.values_list("pk", "status")}
        self.assertEqual([statuses[pk] for pk in ids], ["rejected", "temporary", "temporary"])
        other_form, other_version = self.publish(
            [file_question("q_a"), file_question("q_b")], settings={"max_total_upload_mb": 1}
        )
        half = b"%PDF-" + b"0" * (MB // 2 + 10)
        self.assertEqual(self.upload(other_form, other_version, "q_a", upload_file("a.pdf", half)).status_code, 201)
        over = self.upload(other_form, other_version, "q_b", upload_file("b.pdf", half))
        self.assertEqual((over.status_code, over.data["code"]), (400, "file_too_large"))

    def test_guest_quotas_are_per_browser_session(self):
        for _ in range(20):
            self.assertEqual(self.upload(self.form, self.version).status_code, 201)
            DynamicFormUpload.objects.update(status=UploadStatus.REJECTED)
        response = self.upload(self.form, self.version)
        self.assertEqual((response.status_code, response.data["code"]), (400, "upload_quota_exceeded"))
        from rest_framework.test import APIClient

        self.assertEqual(self.upload(self.form, self.version, client=APIClient()).status_code, 201)

    def test_requests_that_do_not_name_a_file_question_are_refused(self):
        self.assertEqual(self.upload(self.form, self.version, "q_missing").data["code"], "invalid_request")
        missing = self.client.post(
            self.url(self.form, "uploads/"),
            {"version_id": str(self.version.pk), "field_id": "q_file"},
            format="multipart",
        )
        self.assertEqual((missing.status_code, missing.data["code"]), (400, "invalid_file"))
        bad = self.client.post(self.url(self.form, "uploads/"), {"field_id": "q_file"}, format="multipart")
        self.assertEqual((bad.status_code, bad.data["code"]), (400, "invalid_request"))

    def test_closed_forms_and_stale_versions_take_no_files(self):
        type(self.form).objects.filter(pk=self.form.pk).update(lifecycle_state="closed")
        self.assertEqual(self.upload(self.form, self.version).data["code"], "form_closed")
        form, version = self.publish([file_question()], access_mode="login_required")
        self.assertEqual(self.upload(form, version).data["code"], "login_required")
        self.assertFalse(DynamicFormUpload.objects.exists())
