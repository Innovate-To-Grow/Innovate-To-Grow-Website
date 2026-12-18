"""A guest identity is a free browser session, so one client source must not use up a form's upload allowance: a
cookieless script gets a new session per request, but the per-source ceiling (count and bytes) still applies, other
sources keep uploading, and the form-wide byte cap bounds temporary storage."""

from unittest.mock import patch

from rest_framework.test import APIClient

from apps.dynamic_forms.models import DynamicFormUpload
from apps.dynamic_forms.services.uploads.access.binding import attach_uploads
from apps.dynamic_forms.services.uploads.intake import limits
from apps.dynamic_forms.tests.api.support import FormApiTestCase
from apps.dynamic_forms.tests.helpers import question

ATTACKER = "203.0.113.7"
CAMPUS = "198.51.100.20"


class SourceCeilingTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = self.publish([question("q_file", "file_upload", "Files", config={"max_files": 10})])

    def _upload_from(self, address):
        # A fresh client per request: no session cookie, so every upload is a brand-new guest principal.
        client = APIClient(REMOTE_ADDR=address)
        return self.upload(self.form, self.version, client=client)

    def test_new_sessions_from_one_source_hit_the_per_source_ceiling_not_the_form_cap(self):
        with patch.object(limits, "FORM_UPLOADS_PER_SOURCE_PER_HOUR", 2):
            self.assertEqual(self._upload_from(ATTACKER).status_code, 201)
            self.assertEqual(self._upload_from(ATTACKER).status_code, 201)
            refused = self._upload_from(ATTACKER)
            self.assertEqual(refused.status_code, 400)
            self.assertEqual(refused.data["code"], "upload_quota_exceeded")
            self.assertEqual(self._upload_from(CAMPUS).status_code, 201)
        guests = set(DynamicFormUpload.objects.values_list("guest_ref", flat=True))
        self.assertEqual(len(guests), 3)

    def test_removed_files_keep_counting_for_their_source(self):
        with patch.object(limits, "FORM_UPLOADS_PER_SOURCE_PER_HOUR", 1):
            client = APIClient(REMOTE_ADDR=ATTACKER)
            upload_id = self.upload(self.form, self.version, client=client).data["id"]
            self.assertEqual(client.delete(self.url(self.form, f"uploads/{upload_id}/")).status_code, 204)
            self.assertEqual(self._upload_from(ATTACKER).data["code"], "upload_quota_exceeded")

    def test_bytes_are_capped_per_source_and_per_form(self):
        size = self._upload_from(ATTACKER).data["size"]
        with patch.object(limits, "FORM_UPLOAD_BYTES_PER_SOURCE_PER_HOUR", size + 1):
            self.assertEqual(self._upload_from(ATTACKER).data["code"], "upload_quota_exceeded")
            self.assertEqual(self._upload_from(CAMPUS).status_code, 201)
        with patch.object(limits, "FORM_TEMPORARY_BYTES_PER_HOUR", 2 * size + 1):
            self.assertEqual(self._upload_from(CAMPUS).data["code"], "upload_quota_exceeded")

    def test_the_source_is_stored_hashed_and_cleared_once_attached(self):
        upload = self._upload_from(ATTACKER).data
        row = DynamicFormUpload.objects.get(pk=upload["id"])
        self.assertEqual(len(row.source_ref), 64)
        self.assertNotIn(ATTACKER, row.source_ref)
        attach_uploads([row], None)
        row.refresh_from_db()
        self.assertEqual(row.source_ref, "")
