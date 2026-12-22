"""Without the background worker: the export runs after the request commits (a thread, or inline in tests)."""

from unittest.mock import patch

from django.db import OperationalError
from django.test import override_settings

from apps.core.models import BackgroundJob
from apps.dynamic_forms.constants import ExportStatus
from apps.dynamic_forms.services.exports.jobs.errors import NOT_STARTED, TEMPORARY_FAILURE
from apps.dynamic_forms.services.exports.requests.dispatch import run_export_inline
from apps.dynamic_forms.tests.exports.support import ExportTestCase, publish_items, respond
from apps.dynamic_forms.tests.helpers import question

DISPATCH = "apps.dynamic_forms.services.exports.requests.dispatch"
EXECUTE = "apps.dynamic_forms.services.exports.jobs.execute"


@override_settings(BACKGROUND_JOBS_ENABLED=False)
class InlineExportTests(ExportTestCase):
    def setUp(self):
        super().setUp()
        version = publish_items(self.form, [question("q_title", "short_text", "Project title")])
        respond(self.form, version, {"q_title": "One"})

    @override_settings(DYNAMIC_FORMS_EXPORTS_RUN_SYNC=True)
    def test_runs_synchronously_after_commit_when_the_sync_flag_is_on(self):
        with self.captureOnCommitCallbacks(execute=True):
            export = self.export("csv")
            export.refresh_from_db()
            self.assertEqual(export.status, ExportStatus.QUEUED)

        export.refresh_from_db()
        self.assertEqual(export.status, ExportStatus.COMPLETED)
        self.assertFalse(BackgroundJob.objects.exists())

    def test_starts_a_daemon_thread_after_commit(self):
        with patch(f"{DISPATCH}.start_in_process_task") as start, self.captureOnCommitCallbacks(execute=True):
            export = self.export("csv")
            start.assert_not_called()

        target, export_id = start.call_args.args
        self.assertEqual((target, export_id), (run_export_inline, str(export.pk)))
        self.assertTrue(start.call_args.kwargs["best_effort_start"])
        target(export_id)
        export.refresh_from_db()
        self.assertEqual(export.status, ExportStatus.COMPLETED)

    def test_a_thread_that_cannot_start_fails_the_export(self):
        with patch(f"{DISPATCH}.start_in_process_task", return_value=None), self.captureOnCommitCallbacks(execute=True):
            export = self.export("csv")
        export.refresh_from_db()
        self.assertEqual((export.status, export.error), (ExportStatus.FAILED, NOT_STARTED))

    def test_a_temporary_error_fails_the_inline_run_so_it_can_be_retried(self):
        export = self.export("csv")
        with patch(f"{EXECUTE}.build_artifact", side_effect=OperationalError("db gone")):
            run_export_inline(str(export.pk))
        export.refresh_from_db()
        self.assertEqual((export.status, export.error), (ExportStatus.FAILED, TEMPORARY_FAILURE))
        with patch(f"{EXECUTE}.build_artifact", side_effect=KeyError("x")), self.assertLogs(EXECUTE, "ERROR"):
            other = self.export("csv")
            run_export_inline(str(other.pk))
        other.refresh_from_db()
        self.assertEqual(other.status, ExportStatus.FAILED)
