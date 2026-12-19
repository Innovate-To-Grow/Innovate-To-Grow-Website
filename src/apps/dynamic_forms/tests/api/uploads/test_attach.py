"""Uploads in submissions: attached atomically, never reusable, only the principal's own temporary files."""

import json
from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APIClient

from apps.dynamic_forms.constants import ScanStatus, UploadStatus
from apps.dynamic_forms.models import DynamicFormResponse, DynamicFormUpload
from apps.dynamic_forms.tests.api.support import FormApiTestCase, upload_file
from apps.dynamic_forms.tests.helpers import make_member, question

ITEMS = [
    question("q_file", "file_upload", "Proposal", required=True, config={"max_files": 2}),
    question("q_other", "file_upload", "Other"),
]


class AttachTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = self.publish(ITEMS)

    def uploaded(self, field_id="q_file", *, client=None, name="Proposal.pdf") -> str:
        response = self.upload(self.form, self.version, field_id, upload_file(name), client=client)
        self.assertEqual(response.status_code, 201, response.data)
        return response.data["id"]

    def assert_refused(self, upload_ids, *, client=None, field_id="q_file"):
        response = self.submit(self.form, self.version, {field_id: upload_ids}, client=client)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(response.data["code"], "invalid_answers")
        self.assertIn(field_id, response.data["field_errors"])

    def test_authorized_files_are_attached_with_the_submission(self):
        first, second = self.uploaded(name="Proposal.pdf"), self.uploaded(name="Budget.pdf")
        response = self.submit(self.form, self.version, {"q_file": [first, second]})
        self.assertEqual(response.status_code, 201, response.data)
        stored = DynamicFormResponse.objects.get()
        entry = stored.answers["items"][0]
        self.assertEqual(entry["value"], [first, second])
        self.assertEqual([file["name"] for file in entry["files"]], ["Proposal.pdf", "Budget.pdf"])
        self.assertEqual(entry["display"], "Proposal.pdf, Budget.pdf")
        for upload in DynamicFormUpload.objects.all():
            self.assertEqual((upload.status, upload.response, upload.expires_at), (UploadStatus.ATTACHED, stored, None))
        self.assertNotIn("dynamic_forms/uploads", json.dumps(stored.answers))

    def test_an_attached_file_cannot_be_reused_by_another_submission(self):
        upload_id = self.uploaded()
        self.assertEqual(self.submit(self.form, self.version, {"q_file": [upload_id]}).status_code, 201)
        self.assert_refused([upload_id])

    def test_foreign_expired_quarantined_and_misplaced_files_are_refused(self):
        foreign = self.uploaded(client=APIClient())
        expired = self.uploaded()
        DynamicFormUpload.objects.filter(pk=expired).update(expires_at=timezone.now() - timedelta(seconds=1))
        quarantined = self.uploaded()
        DynamicFormUpload.objects.filter(pk=quarantined).update(scan_status=ScanStatus.QUARANTINED)
        other_field = self.uploaded("q_other")
        for upload_id in (foreign, expired, quarantined, other_field, "8b0d5f9e-9d4f-4cbe-8f8e-000000000000"):
            with self.subTest(upload_id=upload_id):
                self.assert_refused([upload_id])
        self.assertEqual(DynamicFormUpload.objects.filter(status=UploadStatus.ATTACHED).count(), 0)

    def test_a_signed_in_visitor_of_a_public_form_uses_their_own_uploads_only(self):
        member = make_member(email="m@example.com")
        self.client.force_authenticate(member)
        mine = self.uploaded()
        self.assertIsNone(DynamicFormUpload.objects.get(pk=mine).member)  # unlinked on a public form
        guest = APIClient()
        self.assert_refused([mine], client=guest)
        self.assertEqual(self.submit(self.form, self.version, {"q_file": [mine]}).status_code, 201)

    def test_a_file_from_an_older_version_is_refused(self):
        upload_id = self.uploaded()
        self.form.draft_schema = {"items": [*ITEMS, question("q_more", label="More")]}
        self.form.save()
        from apps.dynamic_forms.tests.helpers import publish_form

        self.version = publish_form(self.form)
        self.assert_refused([upload_id])

    def test_files_that_no_longer_fit_the_question_are_refused(self):
        upload_id = self.uploaded()
        DynamicFormUpload.objects.filter(pk=upload_id).update(extension="exe")
        self.assert_refused([upload_id])

    def test_a_concurrently_attached_upload_rolls_the_submission_back(self):
        from unittest.mock import patch

        from apps.dynamic_forms.services.uploads.access.binding import attach_uploads

        upload_id = self.uploaded()

        def racing_attach(uploads, response):
            DynamicFormUpload.objects.filter(pk=upload_id).update(status=UploadStatus.ATTACHED)
            return attach_uploads(uploads, response)

        with patch("apps.dynamic_forms.services.submissions.flows.submit.attach_uploads", side_effect=racing_attach):
            response = self.submit(self.form, self.version, {"q_file": [upload_id]})
        self.assertEqual((response.status_code, response.data["code"]), (409, "submission_conflict"))
        self.assertFalse(DynamicFormResponse.objects.exists())
        self.assertEqual(DynamicFormUpload.objects.get(pk=upload_id).status, UploadStatus.TEMPORARY)


class DeleteUploadTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = self.publish(ITEMS)
        self.upload_id = self.upload(self.form, self.version).data["id"]

    def delete(self, upload_id=None, client=None):
        return (client or self.client).delete(self.url(self.form, f"uploads/{upload_id or self.upload_id}/"))

    def test_the_owner_removes_a_temporary_upload(self):
        name = DynamicFormUpload.objects.get(pk=self.upload_id).file.name
        response = self.delete()
        self.assertEqual(response.status_code, 204)
        upload = DynamicFormUpload.objects.get(pk=self.upload_id)
        self.assertEqual(upload.status, UploadStatus.REJECTED)
        self.assertFalse(self.storage.exists(name))
        self.assertEqual(self.delete().status_code, 404)
        self.assert_not_reusable()

    def assert_not_reusable(self):
        response = self.submit(self.form, self.version, {"q_file": [self.upload_id]})
        self.assertEqual(response.data["code"], "invalid_answers")

    def test_other_respondents_and_attached_files_cannot_be_removed(self):
        self.assertEqual(self.delete(client=APIClient()).status_code, 404)
        self.submit(self.form, self.version, {"q_file": [self.upload_id]})
        self.assertEqual(self.delete().status_code, 404)
        self.assertEqual(DynamicFormUpload.objects.get(pk=self.upload_id).status, UploadStatus.ATTACHED)

    def test_a_storage_failure_still_rejects_the_upload(self):
        from unittest.mock import patch

        with (
            patch.object(self.storage, "delete", side_effect=OSError("disk")),
            self.assertLogs("apps.dynamic_forms.services.uploads.intake.room", "WARNING"),
        ):
            self.assertEqual(self.delete().status_code, 204)
        self.assertEqual(DynamicFormUpload.objects.get(pk=self.upload_id).status, UploadStatus.REJECTED)
