"""Stored files follow their rows: deleted after commit, kept on rollback, failures logged without the key."""

from unittest.mock import Mock

from django.db import transaction

from apps.dynamic_forms.models import DynamicFormUpload
from apps.dynamic_forms.services.exports.upkeep import delete_stored_file
from apps.dynamic_forms.tests.exports.support import ExportTestCase, attach_upload, publish_items, respond
from apps.dynamic_forms.tests.helpers import question

FILES = "apps.dynamic_forms.services.exports.upkeep.files"


class FileCleanupTests(ExportTestCase):
    def setUp(self):
        super().setUp()
        version = publish_items(self.form, [question("q_file", "file_upload", "File")])
        self.response = respond(self.form, version, {}, files={"q_file": [("a.pdf", b"%PDF", {})]})
        self.upload = DynamicFormUpload.objects.get()

    def test_deleting_a_response_removes_its_files_after_commit(self):
        name = self.upload.file.name
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            self.response.delete()
            self.assertTrue(self.storage.exists(name))
        self.assertEqual(len(callbacks), 1)
        self.assertFalse(self.storage.exists(name))

    def test_a_rolled_back_deletion_keeps_the_file(self):
        name = self.upload.file.name
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            try:
                with transaction.atomic():
                    self.upload.delete()
                    raise RuntimeError("rollback")
            except RuntimeError:
                pass
        self.assertEqual(callbacks, [])
        self.assertTrue(self.storage.exists(name))

    def test_rows_without_a_file_and_delete_failures(self):
        bare = attach_upload(self.response, "q_file", "b.pdf")
        DynamicFormUpload.objects.filter(pk=bare.pk).update(file="")
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            DynamicFormUpload.objects.get(pk=bare.pk).delete()
        self.assertEqual(callbacks, [])
        self.assertFalse(delete_stored_file(self.storage, ""))
        self.assertTrue(delete_stored_file(Mock(delete=Mock(side_effect=FileNotFoundError)), "x"))
        storage = Mock(delete=Mock(side_effect=PermissionError("dynamic_forms/uploads/secret")))
        with self.assertLogs(FILES, "WARNING") as logs:
            self.assertFalse(delete_stored_file(storage, "dynamic_forms/uploads/secret"))
        self.assertNotIn("secret", logs.output[0])
        self.assertIn("PermissionError", logs.output[0])
