"""Pieces of the export run: the frozen id list, progress writes, abandoned builds and cancelled jobs."""

import os
import shutil
import tempfile
from unittest.mock import Mock, patch

from django.test import override_settings

from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import claim_jobs, process_claimed_job
from apps.dynamic_forms.constants import ExportStatus
from apps.dynamic_forms.models import DynamicFormExport
from apps.dynamic_forms.services.exports.jobs.build import build_artifact
from apps.dynamic_forms.services.exports.jobs.errors import ExportCancelled
from apps.dynamic_forms.services.exports.jobs.responses import frozen_ids, iter_responses, load_selection
from apps.dynamic_forms.services.exports.jobs.state import PROGRESS_EVERY, Progress
from apps.dynamic_forms.tests.exports.support import ExportTestCase, publish_items, respond
from apps.dynamic_forms.tests.helpers import question


class ExportInternalsTests(ExportTestCase):
    def setUp(self):
        super().setUp()
        version = publish_items(self.form, [question("q_file", "file_upload", "File")])
        self.first = respond(self.form, version, {}, files={"q_file": [("a.pdf", b"%PDF a", {})]})
        self.second = respond(self.form, version, {})

    def test_frozen_ids_skip_junk_and_duplicates(self):
        export = self.export("csv")
        export.response_ids = ["junk", str(self.second.pk), str(self.first.pk), str(self.second.pk)]
        self.assertEqual(frozen_ids(export), [self.second.pk, self.first.pk])
        export.response_ids = "not a list"
        self.assertEqual(frozen_ids(export), [])

    def test_responses_deleted_during_the_run_are_skipped(self):
        export = self.export("csv")
        selection = load_selection(export)
        self.second.delete()
        self.assertEqual([response.pk for response, _uploads in iter_responses(export, selection)], [self.first.pk])

    def test_progress_is_written_in_steps_and_notices_cancellation(self):
        export = self.export("csv")
        DynamicFormExport.objects.filter(pk=export.pk).update(status=ExportStatus.RUNNING)
        heartbeat = Mock()
        progress = Progress(export.pk, heartbeat=heartbeat)
        for _row in range(PROGRESS_EVERY):
            progress.advance()
        export.refresh_from_db()
        self.assertEqual((export.processed, heartbeat.call_count), (PROGRESS_EVERY, 1))
        DynamicFormExport.objects.filter(pk=export.pk).update(status=ExportStatus.FAILED)
        with self.assertRaises(ExportCancelled):
            progress.flush()

    def test_an_abandoned_build_closes_its_files_for_the_working_directory_cleanup(self):
        export = self.export("complete_zip")
        workdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, workdir, ignore_errors=True)
        progress = Mock(advance=Mock(side_effect=ExportCancelled))
        with self.assertRaises(ExportCancelled):
            build_artifact(export, load_selection(export), workdir=workdir, progress=progress)
        self.assertEqual(sorted(os.listdir(workdir)), ["Responses.csv", "export.zip"])
        csv_export = self.export("csv")
        with self.assertRaises(ExportCancelled):
            build_artifact(csv_export, load_selection(csv_export), workdir=workdir, progress=progress)

    @override_settings(BACKGROUND_JOBS_ENABLED=True)
    def test_a_job_whose_export_was_cancelled_succeeds_quietly(self):
        self.export("csv")
        job = claim_jobs(batch_size=1)[0]
        with patch("apps.dynamic_forms.services.exports.jobs.handler.execute_export", side_effect=ExportCancelled):
            process_claimed_job(job)
        self.assertEqual(BackgroundJob.objects.get(pk=job.pk).status, BackgroundJob.Status.SUCCEEDED)
