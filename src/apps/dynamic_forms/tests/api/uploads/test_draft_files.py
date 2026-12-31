"""A member's draft can only restore uploads that could still be submitted with that answer."""

import uuid

from django.utils import timezone
from rest_framework.test import APIClient

from apps.dynamic_forms.constants import ScanStatus, UploadStatus
from apps.dynamic_forms.models import DynamicFormUpload
from apps.dynamic_forms.tests.api.support import FormApiTestCase, pdf_bytes, upload_file
from apps.dynamic_forms.tests.helpers import make_member, publish_form, question


class DraftFileTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = self.publish(
            [
                question(),
                question("q_file", "file_upload", "Proposal", config={"max_files": 2}),
                question("q_other", "file_upload", "Budget"),
            ],
            access_mode="login_required",
            settings={"allow_save_resume": True},
        )
        self.member = make_member(email="kim@example.com")
        self.client.force_authenticate(self.member)
        self.draft_url = self.url(self.form, "draft/")

    def save(self, ids):
        data = {"version_id": str(self.version.pk), "answers": {"q_title": "Wind", "q_file": ids}}
        result = self.client.put(self.draft_url, data, format="json")
        self.assertEqual(result.status_code, 200, result.data)
        return result.data

    def resume(self):
        draft = self.client.get(self.url(self.form, "me/")).data["draft"]
        self.assertEqual(self.client.get(self.draft_url).data, draft)
        return draft

    def test_resume_then_submit_keeps_the_original_files_in_order_without_extending_expiry(self):
        ids = [self.upload(self.form, self.version, file=upload_file(name)).data["id"] for name in ("A.pdf", "B.pdf")]
        before = list(DynamicFormUpload.objects.order_by("pk").values_list("expires_at", flat=True))
        saved = self.save(ids[::-1])
        resumed = self.resume()
        self.assertEqual(saved, resumed)
        self.assertEqual(resumed["answers"]["q_file"], ids[::-1])
        self.assertNotIn("unavailable_file_fields", resumed)
        self.assertEqual(
            resumed["files"]["q_file"],
            [
                {"upload_id": pk, "name": name, "size": len(pdf_bytes()), "content_type": "application/pdf"}
                for pk, name in zip(ids[::-1], ("B.pdf", "A.pdf"), strict=True)
            ],
        )
        self.assertEqual(list(DynamicFormUpload.objects.order_by("pk").values_list("expires_at", flat=True)), before)
        result = self.submit(self.form, self.version, resumed["answers"])
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(
            DynamicFormUpload.objects.filter(status=UploadStatus.ATTACHED, response_id=result.data["id"]).count(), 2
        )

    def test_unavailable_files_are_reported_without_dropping_other_answers(self):
        first, second = [self.upload(self.form, self.version).data["id"] for _ in range(2)]
        self.save([first, second])
        DynamicFormUpload.objects.filter(pk=first).update(expires_at=timezone.now())
        draft = self.resume()
        self.assertEqual(draft["unavailable_file_fields"], ["Proposal"])
        self.assertEqual(draft["answers"], {"q_title": "Wind", "q_file": [second]})
        self.assertEqual([file["upload_id"] for file in draft["files"]["q_file"]], [second])
        DynamicFormUpload.objects.filter(pk=second).update(scan_status=ScanStatus.QUARANTINED)
        self.assert_unavailable(self.resume())

    def assert_unavailable(self, draft):
        self.assertEqual(draft["answers"], {"q_title": "Wind", "q_file": None})
        self.assertNotIn("files", draft)
        self.assertEqual(draft["unavailable_file_fields"], ["Proposal"])

    def test_other_owners_questions_forms_and_submitted_files_never_expose_metadata(self):
        other = APIClient()
        other.force_authenticate(make_member(email="lee@example.com"))
        foreign = self.upload(self.form, self.version, client=other).data["id"]
        other_question = self.upload(self.form, self.version, "q_other").data["id"]
        other_form, other_version = self.publish(
            [question("q_file", "file_upload", "Attachment")], access_mode="login_required"
        )
        other_upload = self.upload(other_form, other_version).data["id"]
        attached = self.upload(self.form, self.version).data["id"]
        self.assertEqual(self.submit(self.form, self.version, {"q_file": [attached]}).status_code, 201)
        for pk in (foreign, other_question, other_upload, attached, str(uuid.uuid4()), "malformed"):
            with self.subTest(pk=pk):
                self.assert_unavailable(self.save([pk]))
                self.assert_unavailable(self.resume())

    def test_republishing_reports_the_label_of_the_removed_file_question(self):
        upload = self.upload(self.form, self.version).data["id"]
        self.save([upload])
        self.form.draft_schema = {"items": [question()]}
        self.form.save()
        publish_form(self.form)
        self.assert_unavailable(self.resume())
