"""Quarantine and release one file: review_responses only, confirmed with a POST, audited."""

from apps.dynamic_forms.constants import AuditAction, ScanStatus
from apps.dynamic_forms.tests.helpers import make_published_form

from ..support import AdminCase, admin_user, attach, file_items, grant, respond, response_url


class QuarantineTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.form, version = make_published_form(owner=self.owner, items=file_items())
        self.response = respond(self.form, version, {"q_title": "One"})
        self.upload = attach(self.response)

    def test_quarantine_then_release(self):
        url = response_url("upload_quarantine", self.upload.pk)
        page = self.client.get(url)
        self.assertContains(page, "Quarantine this file")
        self.assertContains(page, 'name="reason"')
        response = self.client.post(url, {"reason": "  Suspicious   macro "})
        self.assertRedirects(response, response_url("change", self.response.pk), fetch_redirect_response=False)
        self.upload.refresh_from_db()
        self.assertEqual(
            (self.upload.scan_status, self.upload.quarantine_reason), (ScanStatus.QUARANTINED, "Suspicious macro")
        )
        self.client.post(url)
        self.assertEqual(self.audit_actions(self.form).count(AuditAction.UPLOAD_QUARANTINED), 1)
        self.client.post(response_url("upload_release", self.upload.pk))
        self.upload.refresh_from_db()
        self.assertEqual((self.upload.scan_status, self.upload.quarantine_reason), (ScanStatus.NOT_SCANNED, ""))
        self.assertIn(AuditAction.UPLOAD_RELEASED, self.audit_actions(self.form))

    def test_review_responses_is_required(self):
        self.login(grant(self.form, admin_user("Val"), "view_responses", "download_files"))
        url = response_url("upload_quarantine", self.upload.pk)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.upload.refresh_from_db()
        self.assertEqual(self.upload.scan_status, ScanStatus.NOT_SCANNED)

    def test_view_responses_is_required_too(self):
        self.login(grant(self.form, admin_user("Wes"), "review_responses"))
        url = response_url("upload_quarantine", self.upload.pk)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.upload.refresh_from_db()
        self.assertEqual(self.upload.scan_status, ScanStatus.NOT_SCANNED)

    def test_unknown_upload_is_404(self):
        url = response_url("upload_quarantine", "00000000-0000-0000-0000-000000000000")
        self.assertEqual(self.client.get(url).status_code, 404)
