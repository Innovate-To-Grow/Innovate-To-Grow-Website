"""Edge cases of private-export key validation, deletion jobs and orphan discovery."""

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.core.files.base import ContentFile
from django.utils import timezone

from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import PermanentJobError
from apps.system_intelligence.services.tools.exports.cleanup import (
    CLEANUP_JOB,
    delete_export_job,
    is_export_key,
    iter_export_keys,
    iter_private_orphans,
)
from apps.system_intelligence.services.tools.exports.migration import migrate_export

from .storage_case import ExportStorageTestCase


def _job(name):
    return SimpleNamespace(payload={"name": name})


class ExportKeyValidationTests(ExportStorageTestCase):
    def test_only_canonical_export_keys_are_accepted(self):
        pk = uuid4()
        self.assertTrue(is_export_key(f"system_intelligence_exports/{pk}/a.xlsx"))
        rejected = [
            None,
            42,
            f"system_intelligence_exports/{pk}/sub/a.xlsx",
            f"other_prefix/{pk}/a.xlsx",
            f"system_intelligence_exports/{pk}/a.csv",
            f"system_intelligence_exports/{pk}/a\\b.xlsx",
            f"system_intelligence_exports//{pk}/a.xlsx",
            f"system_intelligence_exports/{str(pk).upper()}/a.xlsx",
            f"system_intelligence_exports/{pk.hex}/a.xlsx",
            "system_intelligence_exports/not-a-uuid/a.xlsx",
            f"/system_intelligence_exports/{pk}/a.xlsx",
        ]
        for name in rejected:
            with self.subTest(name=name):
                self.assertFalse(is_export_key(name))


class DeleteExportJobTests(ExportStorageTestCase):
    def test_invalid_key_is_a_permanent_failure_and_deletes_nothing(self):
        self.private.save("system_intelligence_exports/x/a.xlsx", ContentFile(b"x"))
        with self.assertRaises(PermanentJobError):
            delete_export_job(_job("system_intelligence_exports/../a.xlsx"))
        with self.assertRaises(PermanentJobError):
            delete_export_job(_job(None))
        self.assertTrue(self.private.exists("system_intelligence_exports/x/a.xlsx"))

    def test_live_export_still_using_the_key_is_kept(self):
        export, key = self.make_export()
        self.assertEqual(migrate_export(export.pk), "migrated")
        delete_export_job(_job(key))
        self.assertTrue(self.private.exists(key))

    def test_legacy_only_export_protects_its_key_in_private_storage(self):
        _export, key = self.make_export()
        self.private.save(key, ContentFile(b"copy"))
        delete_export_job(_job(key))
        self.assertTrue(self.private.exists(key))

    def test_already_missing_file_is_success(self):
        key = f"system_intelligence_exports/{uuid4()}/gone.xlsx"
        with patch.object(self.private, "delete", side_effect=FileNotFoundError) as delete:
            self.assertIsNone(delete_export_job(_job(key)))
        delete.assert_called_once_with(key)

    def test_deleting_export_without_private_file_queues_nothing(self):
        export, _key = self.make_export()
        export.delete()
        self.assertFalse(BackgroundJob.objects.filter(kind=CLEANUP_JOB).exists())


class OrphanDiscoveryTests(ExportStorageTestCase):
    def test_missing_prefix_yields_nothing(self):
        self.assertEqual(list(iter_export_keys(self.private)), [])

    def test_skips_vanished_directories_and_invalid_names(self):
        good = f"system_intelligence_exports/{uuid4()}/a.xlsx"
        self.private.save(good, ContentFile(b"a"))
        self.private.save(f"system_intelligence_exports/{uuid4()}/notes.txt", ContentFile(b"a"))
        real_listdir = self.private.listdir

        def listdir(path):
            if path == "system_intelligence_exports":
                directories, files = real_listdir(path)
                return [*directories, "vanished"], files
            return real_listdir(path)

        with patch.object(self.private, "listdir", side_effect=listdir):
            self.assertEqual(list(iter_export_keys(self.private)), [good])

    def test_orphan_that_vanishes_before_mtime_is_skipped(self):
        self.private.save(f"system_intelligence_exports/{uuid4()}/a.xlsx", ContentFile(b"a"))
        with patch.object(self.private, "get_modified_time", side_effect=FileNotFoundError):
            self.assertEqual(list(iter_private_orphans()), [])

    def test_old_copy_of_a_retired_key_whose_export_moved_on_is_an_orphan(self):
        export, key = self.make_export()
        self.assertEqual(migrate_export(export.pk), "migrated")
        stale = f"system_intelligence_exports/{export.pk}/older.xlsx"
        self.private.save(stale, ContentFile(b"old"))
        with patch.object(self.private, "get_modified_time", return_value=timezone.now() - timedelta(days=2)):
            self.assertEqual(list(iter_private_orphans()), [stale])
