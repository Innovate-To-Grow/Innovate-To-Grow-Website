"""Outcome codes of ``migrate_export`` that the happy-path tests do not reach."""

from uuid import uuid4

from django.core.files.base import ContentFile

from apps.system_intelligence.models import SystemIntelligenceExport
from apps.system_intelligence.services.tools.exports.migration import migrate_export

from .storage_case import ExportStorageTestCase


class MigrateExportOutcomeTests(ExportStorageTestCase):
    def test_unknown_or_fileless_export_is_unchanged(self):
        self.assertEqual(migrate_export(uuid4()), "unchanged")
        export, _key = self.make_export()
        SystemIntelligenceExport.objects.filter(pk=export.pk).update(file="")
        self.assertEqual(migrate_export(export.pk), "unchanged")

    def test_key_that_names_another_export_is_refused(self):
        foreign = f"system_intelligence_exports/{uuid4()}/members.xlsx"
        export, _key = self.make_export(key=foreign)
        self.assertEqual(migrate_export(export.pk), "invalid_key")
        self.assertEqual(migrate_export(export.pk, retire=True), "invalid_key")
        self.assertFalse(self.private.exists(foreign))
        self.assertTrue(self.legacy.exists(foreign))

    def test_non_export_key_is_refused(self):
        export, _key = self.make_export(key="elsewhere/secret.xlsx")
        self.assertEqual(migrate_export(export.pk), "invalid_key")

    def test_missing_legacy_without_private_copy(self):
        export, _key = self.make_export(store=False)
        self.assertEqual(migrate_export(export.pk), "missing_legacy")
        export.refresh_from_db()
        self.assertEqual(export.private_file.name, "")

    def test_missing_legacy_after_migration_is_unchanged(self):
        export, key = self.make_export()
        self.assertEqual(migrate_export(export.pk), "migrated")
        self.legacy.delete(key)
        self.assertEqual(migrate_export(export.pk), "unchanged")

    def test_matching_private_copy_without_reference_is_adopted(self):
        export, key = self.make_export()
        self.private.save(key, ContentFile(b"spreadsheet"))
        self.assertEqual(migrate_export(export.pk), "migrated")
        export.refresh_from_db()
        self.assertEqual(export.private_file.name, key)
        self.assertEqual(self.private.listdir(f"system_intelligence_exports/{export.pk}")[1], ["members.xlsx"])

    def test_retire_refuses_when_private_copy_vanished(self):
        export, key = self.make_export()
        self.assertEqual(migrate_export(export.pk), "migrated")
        self.private.delete(key)
        self.assertEqual(migrate_export(export.pk, retire=True), "missing_private")
        self.assertTrue(self.legacy.exists(key))

    def test_retire_clears_reference_when_legacy_file_is_already_gone(self):
        export, key = self.make_export()
        self.assertEqual(migrate_export(export.pk), "migrated")
        self.legacy.delete(key)
        self.assertEqual(migrate_export(export.pk, retire=True), "retired")
        export.refresh_from_db()
        self.assertEqual(export.file.name, "")
        self.assertTrue(self.private.exists(key))

    def test_retire_refuses_on_checksum_mismatch(self):
        export, key = self.make_export()
        self.assertEqual(migrate_export(export.pk), "migrated")
        self.legacy.delete(key)
        self.legacy.save(key, ContentFile(b"edited later"))
        self.assertEqual(migrate_export(export.pk, retire=True), "checksum_mismatch")
        self.assertTrue(self.legacy.exists(key))
