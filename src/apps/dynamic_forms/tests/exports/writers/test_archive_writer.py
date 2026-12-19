"""``ArchiveWriter`` edge cases: uploads that do not belong, storage errors, unsafe names, abandoned archives."""

import io
import os
import shutil
import tempfile
import zipfile
from unittest.mock import patch

from django.db import OperationalError

from apps.dynamic_forms.constants import UploadStatus
from apps.dynamic_forms.services.exports.jobs.errors import RetryableExportError
from apps.dynamic_forms.services.exports.writers.attachments import ArchiveWriter, entry_files
from apps.dynamic_forms.tests.exports.support import ExportTestCase, publish_items, respond
from apps.dynamic_forms.tests.helpers import question


class ArchiveWriterTests(ExportTestCase):
    def setUp(self):
        super().setUp()
        self.workdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.workdir, ignore_errors=True)
        self.path = os.path.join(self.workdir, "export.zip")
        version = publish_items(self.form, [question("q_file", "file_upload", "File")])
        self.response = respond(self.form, version, {}, files={"q_file": [("a.pdf", b"%PDF a", {})]})
        self.other = respond(self.form, version, {}, files={"q_file": [("b.pdf", b"%PDF b", {})]})
        self.upload = self.response.uploads.get()
        self.writer = ArchiveWriter(self.path, self.workdir)
        self.addCleanup(self.writer.discard)

    def cells(self, uploads):
        return list(self.writer.add_response(self.response, uploads).values())

    def test_uploads_that_are_absent_foreign_or_not_attached_are_missing(self):
        foreign = self.other.uploads.get()
        self.assertEqual(self.cells({}), ["[omitted: missing]"])
        self.assertEqual(self.cells({str(self.upload.pk): foreign}), ["[omitted: missing]"])
        self.upload.status = UploadStatus.REJECTED
        self.assertEqual(self.cells({str(self.upload.pk): self.upload}), ["[omitted: missing]"])
        self.assertEqual(len(self.writer.omissions), 3)

    def test_storage_errors(self):
        uploads = {str(self.upload.pk): self.upload}
        with patch.object(type(self.storage), "open", side_effect=PermissionError("denied")):
            self.assertEqual(self.cells(uploads), ["[omitted: unreadable]"])
        with patch.object(type(self.storage), "open", side_effect=OperationalError("timeout")):
            with self.assertRaises(RetryableExportError):
                self.cells(uploads)
        self.assertEqual(os.listdir(self.workdir), ["export.zip"])

    def test_unsafe_entry_names_are_refused(self):
        with self.assertRaisesMessage(ValueError, "Unsafe archive entry name."):
            self.writer._write_entry("Attachments/../../evil", io.BytesIO(b"x"))

    def test_discard_leaves_no_partial_entries(self):
        self.cells({str(self.upload.pk): self.upload})
        self.writer.discard()
        with zipfile.ZipFile(self.path) as archive:
            self.assertEqual(archive.namelist(), ["Attachments/0001_Guest/a.pdf"])

    def test_entry_files_reads_old_snapshots_without_file_details(self):
        self.assertEqual(entry_files({"value": ["u1", "u2"]}), [{"upload_id": "u1"}, {"upload_id": "u2"}])
        self.assertEqual(entry_files({"value": "u1"}), [])
        self.assertEqual(entry_files({"value": None, "files": [{"upload_id": "u1"}]}), [])
        self.assertEqual(entry_files({"value": ["u1"], "files": [{"upload_id": "u1"}, "junk"]}), [{"upload_id": "u1"}])
