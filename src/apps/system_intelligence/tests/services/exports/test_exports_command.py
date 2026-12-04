"""The ``system_intelligence_exports`` command: inventory, migrate, retire and orphan queueing."""

from datetime import timedelta
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.core.files.base import ContentFile
from django.core.management import CommandError, call_command
from django.utils import timezone

from apps.core.models import BackgroundJob
from apps.system_intelligence.services.tools.exports.cleanup import CLEANUP_JOB

from .storage_case import ExportStorageTestCase


def _run(*args):
    out, err = StringIO(), StringIO()
    call_command("system_intelligence_exports", *args, stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


class ExportsCommandTests(ExportStorageTestCase):
    def test_inventory_reports_referenced_missing_and_unreferenced_files(self):
        self.make_export()
        _missing, missing_key = self.make_export(store=False)
        stray = f"system_intelligence_exports/{uuid4()}/stray.xlsx"
        self.legacy.save(stray, ContentFile(b"stray"))

        out, err = _run()

        self.assertEqual(out.strip(), "{'missing': 1, 'referenced': 2, 'unreferenced': 1}")
        self.assertIn(f"Missing legacy file: {missing_key!r}", err)
        self.assertIn(f"Unreferenced legacy file: {stray!r}", err)
        # Inventory is read-only: nothing is copied to private storage.
        self.assertEqual(self.private.listdir("")[0], [])

    def test_inventory_with_no_exports_prints_empty_counts(self):
        out, err = _run()
        self.assertEqual(out.strip(), "{}")
        self.assertEqual(err, "")

    def test_apply_migrates_every_export_and_reports_counts(self):
        export, key = self.make_export()

        out, err = _run("--apply")

        self.assertEqual(out.strip(), "{'migrated': 1}")
        self.assertEqual(err, "")
        export.refresh_from_db()
        self.assertEqual(export.private_file.name, key)
        self.assertTrue(self.legacy.exists(key))

    def test_apply_reports_failures_and_raises(self):
        self.make_export()
        broken, _key = self.make_export(store=False)

        with self.assertRaisesMessage(CommandError, "Some exports need review"):
            _run("--apply")
        # The good export was still migrated before the command failed.
        self.assertEqual(len(self.private.listdir("system_intelligence_exports")[0]), 1)

    def test_apply_failure_names_the_export_on_stderr(self):
        broken, _key = self.make_export(store=False)
        err = StringIO()
        with self.assertRaises(CommandError):
            call_command("system_intelligence_exports", "--apply", stdout=StringIO(), stderr=err)
        self.assertEqual(err.getvalue().strip(), f"{broken.pk}: missing_legacy")

    def test_retire_after_apply_removes_legacy_copy(self):
        export, key = self.make_export()
        _run("--apply")

        out, _err = _run("--retire")

        self.assertEqual(out.strip(), "{'retired': 1}")
        self.assertFalse(self.legacy.exists(key))
        export.refresh_from_db()
        self.assertEqual(export.file.name, "")
        # A retired export no longer has a legacy file, so a second pass sees nothing to do.
        self.assertEqual(_run("--retire")[0].strip(), "{}")

    def test_retire_without_migration_fails(self):
        self.make_export()
        with self.assertRaisesMessage(CommandError, "Some exports need review"):
            _run("--retire")

    def test_modes_are_mutually_exclusive(self):
        with self.assertRaises(CommandError):
            _run("--apply", "--retire")

    def test_queue_private_orphans_enqueues_only_old_orphans(self):
        old = f"system_intelligence_exports/{uuid4()}/old.xlsx"
        self.private.save(old, ContentFile(b"old"))
        with patch.object(self.private, "get_modified_time", return_value=timezone.now() - timedelta(days=2)):
            out, _err = _run("--queue-private-orphans")

        self.assertEqual(out.strip(), "Submitted 1 private orphan(s) to the cleanup queue.")
        job = BackgroundJob.objects.get(kind=CLEANUP_JOB)
        self.assertEqual(job.payload, {"name": old})
        self.assertTrue(job.dedupe_key.startswith("orphan:"))

    def test_queue_private_orphans_with_nothing_to_do(self):
        out, _err = _run("--queue-private-orphans")
        self.assertEqual(out.strip(), "Submitted 0 private orphan(s) to the cleanup queue.")
        self.assertFalse(BackgroundJob.objects.filter(kind=CLEANUP_JOB).exists())
