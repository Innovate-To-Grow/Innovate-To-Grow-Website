"""Running an export: permission re-checked at execution, frozen selection, cancellation and failure outcomes."""

import datetime
from unittest.mock import patch

from django.db import OperationalError

from apps.dynamic_forms.access import revoke_grant, set_grant
from apps.dynamic_forms.constants import ExportStatus
from apps.dynamic_forms.models import DynamicFormExport
from apps.dynamic_forms.services.exports.jobs.errors import (
    BUILD_FAILED,
    PERMISSION_REVOKED,
    ExportCancelled,
    ExportFailed,
    RetryableExportError,
)
from apps.dynamic_forms.services.exports.jobs.execute import SKIPPED, execute_export
from apps.dynamic_forms.tests.exports.support import ExportTestCase, publish_items, read_csv, respond
from apps.dynamic_forms.tests.helpers import make_admin, question

EXECUTE = "apps.dynamic_forms.services.exports.jobs.execute"


class ExecuteExportTests(ExportTestCase):
    def setUp(self):
        super().setUp()
        self.version = publish_items(self.form, [question("q_title", "short_text", "Project title")])
        self.first = respond(self.form, self.version, {"q_title": "One"})
        self.second = respond(self.form, self.version, {"q_title": "Two"})

    def test_responses_submitted_or_deleted_after_the_request_are_not_exported(self):
        export = self.export("csv")
        respond(self.form, self.version, {"q_title": "Late"})
        self.second.delete()

        self.assertEqual(execute_export(export.pk), ExportStatus.COMPLETED)

        export.refresh_from_db()
        with export.file.open("rb") as handle:
            rows = read_csv(handle.read())
        self.assertEqual([row[9] for row in rows[1:]], ["One"])
        self.assertEqual((export.total, export.processed), (1, 1))
        self.assertIsNotNone(export.expires_at)
        self.assertEqual(export.expires_at - export.completed_at, datetime.timedelta(days=7))

    def test_a_revoked_capability_fails_the_export_at_execution(self):
        export = self.export("complete_zip")
        revoke_grant(self.form, self.owner, actor=self.owner, capabilities=["download_files"])

        self.assertEqual(execute_export(export.pk), ExportStatus.FAILED)

        export.refresh_from_db()
        self.assertEqual((export.status, export.error), (ExportStatus.FAILED, PERMISSION_REVOKED))
        self.assertFalse(export.file)

    def test_losing_view_responses_fails_the_export_at_execution(self):
        export = self.export("csv")
        revoke_grant(self.form, self.owner, actor=self.owner, capabilities=["view_responses"])

        self.assertEqual(execute_export(export.pk), ExportStatus.FAILED)

        export.refresh_from_db()
        self.assertEqual((export.status, export.error), (ExportStatus.FAILED, PERMISSION_REVOKED))
        self.assertFalse(export.file)

    def test_a_deleted_requester_fails_the_export(self):
        other = make_admin(email="other@example.com")
        set_grant(self.form, other, ["view_responses", "export_responses"], granted_by=self.owner)
        export = self.export("csv", actor=other)
        other.delete()

        execute_export(export.pk)

        export.refresh_from_db()
        self.assertEqual(export.error, PERMISSION_REVOKED)

    def test_only_queued_or_running_exports_run(self):
        export = self.export("csv")
        DynamicFormExport.objects.filter(pk=export.pk).update(status=ExportStatus.FAILED)

        self.assertEqual(execute_export(export.pk), SKIPPED)
        self.assertEqual(execute_export("00000000-0000-0000-0000-000000000000"), SKIPPED)

    def test_an_export_deleted_while_running_is_abandoned_and_its_file_removed(self):
        export = self.export("csv")

        def delete_then_complete(*args, **kwargs):
            DynamicFormExport.objects.filter(pk=export.pk).delete()
            return False

        with patch(f"{EXECUTE}.mark_completed", side_effect=delete_then_complete):
            with self.assertRaises(ExportCancelled):
                execute_export(export.pk)
        self.assertEqual(self.storage.listdir(f"dynamic_forms/exports/{self.form.pk}/{export.pk}")[1], [])

    def test_a_cancelled_export_stops_at_the_next_progress_write(self):
        export = self.export("csv")
        with patch(f"{EXECUTE}.mark_running", return_value=False):
            with self.assertRaises(ExportCancelled):
                execute_export(export.pk)

    def test_an_unexpected_error_fails_with_a_generic_message(self):
        export = self.export("csv")
        with patch(f"{EXECUTE}.build_artifact", side_effect=KeyError("answer text")):
            with self.assertLogs(EXECUTE, "ERROR") as logs, self.assertRaises(ExportFailed):
                execute_export(export.pk)
        export.refresh_from_db()
        self.assertEqual((export.status, export.error), (ExportStatus.FAILED, BUILD_FAILED))
        self.assertNotIn("answer text", "".join(logs.output))

    def test_a_temporary_error_is_retryable(self):
        export = self.export("csv")
        with patch(f"{EXECUTE}.build_artifact", side_effect=OperationalError("db gone")):
            with self.assertRaises(RetryableExportError):
                execute_export(export.pk)
        export.refresh_from_db()
        self.assertEqual(export.status, ExportStatus.RUNNING)

    def test_a_discard_failure_is_logged(self):
        export = self.export("csv")
        with (
            patch(f"{EXECUTE}.mark_completed", return_value=False),
            patch.object(type(self.storage), "delete", side_effect=OSError("denied")),
            self.assertLogs(EXECUTE, "WARNING"),
            self.assertRaises(ExportCancelled),
        ):
            execute_export(export.pk)
