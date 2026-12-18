"""``manage.py dynamic_forms_cleanup`` and the worker's hourly maintenance task print counts only."""

import datetime
from io import StringIO

from django.core.management import call_command
from django.utils import timezone

from apps.core.management.operations.worker_maintenance import MAINTENANCE_TASKS
from apps.dynamic_forms.constants import UploadStatus
from apps.dynamic_forms.models import DynamicFormUpload
from apps.dynamic_forms.tests.exports.support import ExportTestCase, attach_upload, publish_items, respond
from apps.dynamic_forms.tests.helpers import question

WORKER_LOG = "apps.core.management.commands.run_background_worker"


class CleanupCommandTests(ExportTestCase):
    def setUp(self):
        super().setUp()
        version = publish_items(self.form, [question("q_file", "file_upload", "File")])
        response = respond(self.form, version, {}, label="Jane Secret")
        upload = attach_upload(response, "q_file", "secret-name.pdf", status=UploadStatus.TEMPORARY)
        DynamicFormUpload.objects.filter(pk=upload.pk).update(
            response=None, expires_at=timezone.now() - datetime.timedelta(hours=1)
        )

    def run_command(self, *args):
        out = StringIO()
        call_command("dynamic_forms_cleanup", *args, stdout=out)
        return out.getvalue()

    def test_dry_run_counts_without_deleting(self):
        output = self.run_command("--dry-run")

        self.assertIn("Dynamic forms cleanup (dry run, nothing changed):", output)
        self.assertIn("  expired temporary uploads deleted: 1", output)
        self.assertEqual(DynamicFormUpload.objects.count(), 1)

    def test_run_deletes_and_prints_counts_only(self):
        output = self.run_command()

        self.assertIn("  expired temporary uploads deleted: 1", output)
        self.assertEqual(len(output.strip().splitlines()), 9)
        for private in ("secret-name", "Jane", str(self.form.pk)):
            self.assertNotIn(private, output)
        self.assertFalse(DynamicFormUpload.objects.exists())

    def test_the_worker_runs_it_last_and_logs_counts_only(self):
        name, task = MAINTENANCE_TASKS[-1]
        self.assertEqual(name, "Dynamic forms cleanup")
        with self.assertLogs(WORKER_LOG, "INFO") as logs:
            task()
        self.assertIn("deleted 1 temporary", logs.output[0])
        self.assertNotIn("secret-name", logs.output[0])
        self.assertFalse(DynamicFormUpload.objects.exists())
