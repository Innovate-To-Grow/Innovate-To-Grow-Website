"""Signed attachment downloads: fresh link made for this Admin, download_files, a submitted response, not
quarantined; safe headers; audited; inline only for real PDF/PNG/JPEG content."""

import time
from unittest.mock import patch

from django.core import signing

from apps.dynamic_forms.admin.attachments import MAX_AGE_SECONDS, SALT, download_url, sign_download
from apps.dynamic_forms.constants import AuditAction, ResponseStatus, ScanStatus
from apps.dynamic_forms.models import DynamicFormAuditEvent
from apps.dynamic_forms.tests.helpers import make_published_form

from ..support import PDF_BYTES, PNG_BYTES, AdminCase, admin_user, attach, file_items, grant, respond, response_url


class DownloadTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = make_published_form(owner=self.owner, items=file_items())
        self.response = respond(self.form, self.version, {"q_title": "One"})
        self.upload = attach(self.response, name='Budget "final"/v2.pdf')

    def fetch(self, upload=None, user=None, **params):
        upload = upload or self.upload
        url = download_url(upload, user or self.owner, inline=params.pop("inline", False))
        return self.client.get(url)

    def test_download_headers_and_audit(self):
        response = self.fetch()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), PDF_BYTES)
        self.assertEqual(response["Content-Type"], "application/octet-stream")
        self.assertTrue(response["Content-Disposition"].startswith("attachment;"))
        self.assertIn("Budget", response["Content-Disposition"])
        self.assertNotIn("/", response["Content-Disposition"].split("filename", 1)[1].replace("filename*", ""))
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(response["Content-Security-Policy"], "sandbox; default-src 'none'")
        self.assertEqual(response["Referrer-Policy"], "no-referrer")
        event = DynamicFormAuditEvent.objects.get(action=AuditAction.ATTACHMENT_DOWNLOADED)
        self.assertEqual((event.form_id, event.target_ref), (self.form.pk, self.upload.pk))
        self.assertNotIn("Budget", str(event.details))

    def test_inline_only_for_sniffed_pdf_png_jpeg(self):
        response = self.fetch(inline=True)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response["Content-Disposition"].startswith("inline;"))
        png = attach(self.response, name="photo.jpg", content=PNG_BYTES, content_type="image/jpeg")
        self.assertEqual(self.fetch(png, inline=True)["Content-Type"], "image/png")
        script = attach(self.response, name="page.pdf", content=b"<html><script>alert(1)</script>")
        response = self.fetch(script, inline=True)
        self.assertEqual(response["Content-Type"], "application/octet-stream")
        self.assertTrue(response["Content-Disposition"].startswith("attachment;"))

    def test_expired_link(self):
        url = download_url(self.upload, self.owner)
        with patch("django.core.signing.time.time", return_value=time.time() + MAX_AGE_SECONDS + 5):
            response = self.client.get(url)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(DynamicFormAuditEvent.objects.filter(action=AuditAction.ATTACHMENT_DOWNLOADED).exists())

    def test_link_of_another_admin_or_tampered(self):
        colleague = grant(self.form, admin_user("Cole"), "download_files")
        url = download_url(self.upload, colleague)
        self.assertEqual(self.client.get(url).status_code, 403)  # the owner opens the colleague's link
        base = response_url("attachment", self.upload.pk)
        self.assertEqual(self.client.get(f"{base}?t=forged").status_code, 403)
        self.assertEqual(self.client.get(base).status_code, 403)
        other_upload_token = sign_download(attach(self.response, name="b.pdf"), self.owner)
        self.assertEqual(self.client.get(f"{base}?t={other_upload_token}").status_code, 403)
        wrong_salt = signing.TimestampSigner(salt="other").sign(f"{self.upload.pk}:{self.owner.pk}")
        self.assertEqual(self.client.get(f"{base}?t={wrong_salt}").status_code, 403)
        self.assertEqual(SALT, "dynamic_forms.attachment")

    def test_quarantined_file(self):
        type(self.upload).objects.filter(pk=self.upload.pk).update(scan_status=ScanStatus.QUARANTINED)
        response = self.fetch()
        self.assertEqual(response.status_code, 403)

    def test_missing_capability(self):
        reader = grant(self.form, admin_user("Rio"), "view_responses", "review_responses")
        self.login(reader)
        self.assertEqual(self.fetch(user=reader).status_code, 403)

    def test_draft_response_files_are_not_served(self):
        draft = respond(self.form, self.version, {}, status=ResponseStatus.DRAFT, member=self.owner)
        self.assertEqual(self.fetch(attach(draft, name="d.pdf")).status_code, 403)

    def test_missing_file_and_unknown_upload(self):
        self.storage.delete(self.upload.file.name)
        self.assertEqual(self.fetch().status_code, 404)
        url = response_url("attachment", "00000000-0000-0000-0000-000000000000")
        self.assertEqual(self.client.get(f"{url}?t=x").status_code, 404)

    def test_get_only(self):
        self.assertEqual(self.client.post(download_url(self.upload, self.owner)).status_code, 405)
