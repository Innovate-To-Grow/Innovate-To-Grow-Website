"""``open_upload_for_download`` / ``can_download``: the only gate an attachment read passes (used by track H)."""

from django.core.exceptions import PermissionDenied

from apps.dynamic_forms.access import grant_all, set_grant
from apps.dynamic_forms.constants import ScanStatus, UploadStatus
from apps.dynamic_forms.models import DynamicFormResponse, DynamicFormUpload
from apps.dynamic_forms.services.uploads import can_download, open_upload_for_download
from apps.dynamic_forms.tests.api.support import FormApiTestCase, pdf_bytes, upload_file
from apps.dynamic_forms.tests.helpers import make_admin, question


class DownloadGateTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = self.publish([question("q_file", "file_upload", "Proposal")])
        self.upload_id = self.upload(self.form, self.version, file=upload_file("Proposal.pdf")).data["id"]
        self.admin = make_admin(email="owner@example.com")
        grant_all(self.form, self.admin)

    def attached(self) -> DynamicFormUpload:
        self.assertEqual(self.submit(self.form, self.version, {"q_file": [self.upload_id]}).status_code, 201)
        return DynamicFormUpload.objects.get(pk=self.upload_id)

    def assert_denied(self, upload, user, message="You do not have access to this file."):
        self.assertFalse(can_download(upload, user=user))
        with self.assertRaisesMessage(PermissionDenied, message):
            open_upload_for_download(upload, user=user)

    def test_an_authorized_admin_reads_a_submitted_attachment(self):
        upload = self.attached()
        self.assertTrue(can_download(upload, user=self.admin))
        with open_upload_for_download(upload, user=self.admin) as handle:
            self.assertEqual(handle.read(), pdf_bytes())

    def test_temporary_and_rejected_files_are_never_served(self):
        upload = DynamicFormUpload.objects.get(pk=self.upload_id)
        self.assert_denied(upload, self.admin)
        upload.status = UploadStatus.REJECTED
        self.assert_denied(upload, self.admin)

    def test_quarantined_files_are_refused(self):
        upload = self.attached()
        upload.scan_status = ScanStatus.QUARANTINED
        self.assert_denied(upload, self.admin, "This file is quarantined and cannot be downloaded.")

    def test_admins_without_the_capability_are_refused(self):
        upload = self.attached()
        reviewer = make_admin(email="reviewer@example.com")
        set_grant(self.form, reviewer, ["view_responses"])
        self.assert_denied(upload, reviewer)
        self.assert_denied(upload, make_admin(email="other@example.com"))

    def test_a_response_that_is_no_longer_submitted_is_refused(self):
        upload = self.attached()
        DynamicFormResponse.objects.filter(pk=upload.response_id).update(status="draft")
        upload.refresh_from_db()
        self.assert_denied(upload, self.admin)
