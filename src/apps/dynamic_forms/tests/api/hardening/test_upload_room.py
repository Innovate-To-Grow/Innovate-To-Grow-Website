"""Files a respondent can no longer see (after a reload, a closed tab or a resumed draft) never block a question:
a new upload replaces the respondent's own oldest unsubmitted files instead of being refused for 24 hours."""

from unittest.mock import patch

from rest_framework.test import APIClient

from apps.dynamic_forms.constants import UploadStatus
from apps.dynamic_forms.models import DynamicFormUpload
from apps.dynamic_forms.services.uploads.intake import room
from apps.dynamic_forms.tests.api.support import FormApiTestCase, upload_file
from apps.dynamic_forms.tests.helpers import question

KB = 1024


def pdf(size_kb: int, name: str = "File.pdf"):
    return upload_file(name, b"%PDF-" + b"0" * (size_kb * KB))


class UploadRoomTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        items = [question("q_a", "file_upload", "A"), question("q_b", "file_upload", "B")]
        self.form, self.version = self.publish(items, settings={"max_total_upload_mb": 1})

    def put(self, field_id, size_kb=1, *, client=None) -> str:
        response = self.upload(self.form, self.version, field_id, pdf(size_kb), client=client)
        self.assertEqual(response.status_code, 201, response.data)
        return response.data["id"]

    def status(self, upload_id) -> str:
        return DynamicFormUpload.objects.get(pk=upload_id).status

    def test_a_reload_never_locks_the_question(self):
        lost = self.put("q_a")
        stored_name = DynamicFormUpload.objects.get(pk=lost).file.name
        second, third = self.put("q_a"), self.put("q_a")
        self.assertEqual([self.status(pk) for pk in (lost, second, third)], ["rejected", "temporary", "temporary"])
        self.assertFalse(self.storage.exists(stored_name))
        response = self.submit(self.form, self.version, {"q_a": [third]})
        self.assertEqual(response.status_code, 201, response.data)

    def test_two_open_copies_of_the_form_keep_their_own_file(self):
        first, second = self.put("q_a"), self.put("q_a")
        for upload_id in (first, second):
            with self.subTest(upload_id=upload_id):
                self.assertEqual(self.submit(self.form, self.version, {"q_a": [upload_id]}).status_code, 201)

    def test_surplus_files_make_way_for_the_form_total(self):
        old_a, old_b = self.put("q_a", 400), self.put("q_b", 400)
        new_a = self.put("q_a", 400)  # old_a can never be submitted together with new_a: it makes way
        new_b = self.put("q_b", 400)
        self.assertEqual([self.status(pk) for pk in (old_a, old_b)], ["rejected", "rejected"])
        response = self.submit(self.form, self.version, {"q_a": [new_a], "q_b": [new_b]})
        self.assertEqual(response.status_code, 201, response.data)

    def test_files_still_in_use_are_never_replaced_for_the_total(self):
        in_use = self.put("q_a", 600)
        response = self.upload(self.form, self.version, "q_b", pdf(600))
        self.assertEqual((response.status_code, response.data["code"]), (400, "file_too_large"))
        self.assertEqual(self.status(in_use), UploadStatus.TEMPORARY)
        self.assertEqual(DynamicFormUpload.objects.count(), 1)

    def test_other_respondents_files_are_never_replaced(self):
        theirs = self.put("q_a", client=APIClient())
        for _ in range(3):
            self.put("q_a")
        self.assertEqual(self.status(theirs), UploadStatus.TEMPORARY)

    def test_a_failed_store_replaces_nothing(self):
        first, second = self.put("q_a"), self.put("q_a")
        with patch.object(DynamicFormUpload, "save", side_effect=RuntimeError("db")), self.assertRaises(RuntimeError):
            self.upload(self.form, self.version, "q_a", pdf(1))
        self.assertEqual([self.status(pk) for pk in (first, second)], ["temporary", "temporary"])

    def test_a_concurrently_attached_file_is_not_rejected_and_storage_errors_are_logged(self):
        first, second = self.put("q_a"), self.put("q_a")
        attached = DynamicFormUpload.objects.get(pk=first)
        DynamicFormUpload.objects.filter(pk=first).update(status=UploadStatus.ATTACHED)
        self.assertEqual(room.reject_uploads([attached], now=attached.created_at), [])
        self.assertEqual(room.reject_uploads([], now=attached.created_at), [])
        with patch.object(self.storage, "delete", side_effect=OSError("down")), self.assertLogs(room.logger, "WARNING"):
            rejected = room.reject_uploads([DynamicFormUpload.objects.get(pk=second)], now=attached.created_at)
        self.assertEqual([row.pk for row in rejected], [DynamicFormUpload.objects.get(pk=second).pk])
        self.assertEqual(self.status(second), UploadStatus.REJECTED)
