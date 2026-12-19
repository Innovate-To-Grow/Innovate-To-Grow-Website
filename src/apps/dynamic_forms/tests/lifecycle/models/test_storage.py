"""Private storage: generated keys, the private storage alias and in-memory storage in tests."""

import uuid
from types import SimpleNamespace

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import InMemoryStorage, storages
from django.test import SimpleTestCase, TestCase

from apps.dynamic_forms.models import DynamicFormExport, DynamicFormUpload
from apps.dynamic_forms.storage import STORAGE_ALIAS, export_path, private_form_storage, upload_path
from apps.dynamic_forms.tests.helpers import make_published_form, use_in_memory_storage


class StoragePathTests(SimpleTestCase):
    def setUp(self):
        self.form_id = uuid.uuid4()
        self.object_id = uuid.uuid4()

    def instance(self, **kwargs):
        return SimpleNamespace(form_id=self.form_id, id=self.object_id, **kwargs)

    def test_upload_keys_never_contain_the_respondents_file_name(self):
        key = upload_path(self.instance(extension="PDF"), "../../Jane Doe CV.pdf")
        self.assertEqual(key, f"dynamic_forms/uploads/{self.form_id}/{self.object_id}/file.pdf")
        self.assertEqual(
            upload_path(self.instance(extension="p/d"), "x"),
            f"dynamic_forms/uploads/{self.form_id}/{self.object_id}/file",
        )
        self.assertTrue(upload_path(self.instance(extension=""), "x").endswith("/file"))

    def test_export_keys_keep_a_sanitized_name_inside_the_export_folder(self):
        prefix = f"dynamic_forms/exports/{self.form_id}/{self.object_id}/"
        self.assertEqual(export_path(self.instance(), "Responses 2026.xlsx"), prefix + "Responses_2026.xlsx")
        self.assertEqual(export_path(self.instance(), "../../etc/passwd"), prefix + "passwd")
        self.assertEqual(export_path(self.instance(), ".."), prefix + "export")

    def test_the_alias_is_private_and_outside_media(self):
        self.assertIs(private_form_storage(), storages[STORAGE_ALIAS])
        location = str(settings.STORAGES[STORAGE_ALIAS]["OPTIONS"]["location"])
        self.assertFalse(location.startswith(str(settings.MEDIA_ROOT)))
        self.assertTrue(location.endswith("private_form_files"))


class InMemoryStorageTests(TestCase):
    def setUp(self):
        self.storage = use_in_memory_storage(self)
        self.form, self.version = make_published_form()

    def test_files_are_saved_under_generated_keys(self):
        upload = DynamicFormUpload(
            form=self.form,
            version=self.version,
            field_id="q_file",
            original_name="Proposal.pdf",
            extension="pdf",
            content_type="application/pdf",
            size=3,
            sha256="0" * 64,
        )
        upload.file.save("Proposal.pdf", ContentFile(b"%PD"), save=True)
        export = DynamicFormExport(form=self.form, format="csv", scope="all")
        export.file.save("Responses.csv", ContentFile(b"a,b"), save=True)
        self.assertIsInstance(self.storage, InMemoryStorage)
        self.assertTrue(self.storage.exists(upload.file.name))
        self.assertEqual(upload.file.name, f"dynamic_forms/uploads/{self.form.pk}/{upload.pk}/file.pdf")
        self.assertEqual(export.file.name, f"dynamic_forms/exports/{self.form.pk}/{export.pk}/Responses.csv")
