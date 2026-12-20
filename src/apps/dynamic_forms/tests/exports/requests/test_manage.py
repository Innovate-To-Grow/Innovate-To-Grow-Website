"""Retry, delete, download checks and the status document of an export."""

import datetime

from django.core.exceptions import PermissionDenied
from django.test import override_settings
from django.utils import timezone

from apps.core.models import BackgroundJob
from apps.dynamic_forms.access import revoke_grant, set_grant
from apps.dynamic_forms.constants import AuditAction, ExportStatus
from apps.dynamic_forms.models import DynamicFormAuditEvent, DynamicFormExport
from apps.dynamic_forms.services.exports import (
    ExportGone,
    ExportNotFound,
    ExportNotReady,
    available_formats,
    can_download,
    check_download,
    delete_export,
    record_download,
    retry_export,
    status_payload,
)
from apps.dynamic_forms.services.exports.jobs.execute import execute_export
from apps.dynamic_forms.services.exports.requests import can_export_any, can_run_export, is_expired
from apps.dynamic_forms.services.exports.requests.create import MAX_ACTIVE_PER_REQUESTER, TOO_MANY_ACTIVE
from apps.dynamic_forms.tests.exports.support import ExportTestCase, publish_items, respond
from apps.dynamic_forms.tests.helpers import make_admin, question


class ManageExportTests(ExportTestCase):
    def setUp(self):
        super().setUp()
        version = publish_items(self.form, [question("q_title", "short_text", "Project title")])
        respond(self.form, version, {"q_title": "One"})
        self.other = make_admin(email="other@example.com")
        set_grant(
            self.form, self.other, ["view_responses", "export_responses", "download_files"], granted_by=self.owner
        )

    def completed(self, fmt="csv"):
        export = self.export(fmt)
        execute_export(export.pk)
        export.refresh_from_db()
        return export

    @override_settings(BACKGROUND_JOBS_ENABLED=True)
    def test_retry_requeues_a_failed_export_with_a_new_job(self):
        export = self.export("csv")
        DynamicFormExport.objects.filter(pk=export.pk).update(status=ExportStatus.FAILED, error="x", processed=1)

        retried = retry_export(export, actor=self.owner)

        self.assertEqual((retried.status, retried.error, retried.processed), (ExportStatus.QUEUED, "", 0))
        keys = sorted(BackgroundJob.objects.values_list("dedupe_key", flat=True))
        self.assertEqual(len(keys), 2)
        self.assertTrue(keys[1].startswith(f"dynamic-form-export:{export.pk}:retry:"))
        event = DynamicFormAuditEvent.objects.filter(action=AuditAction.EXPORT_REQUESTED).first()
        self.assertTrue(event.details["retry"])
        with self.assertRaisesMessage(ValueError, "Only a failed export"):
            retry_export(export, actor=self.owner)

    def test_retry_requires_room_in_the_same_quota_as_a_new_export(self):
        failed = self.export()
        DynamicFormExport.objects.filter(pk=failed.pk).update(status=ExportStatus.FAILED)
        active = [self.export() for _ in range(MAX_ACTIVE_PER_REQUESTER)]
        with self.assertRaisesMessage(ValueError, TOO_MANY_ACTIVE):
            retry_export(failed, actor=self.owner)
        failed.refresh_from_db()
        self.assertEqual(failed.status, ExportStatus.FAILED)
        execute_export(active[0].pk)
        self.assertEqual(retry_export(failed, actor=self.owner).status, ExportStatus.QUEUED)

    def test_retry_and_delete_belong_to_the_requester(self):
        export = self.export("csv")
        DynamicFormExport.objects.filter(pk=export.pk).update(status=ExportStatus.FAILED)
        with self.assertRaises(PermissionDenied):
            retry_export(export, actor=self.other)
        with self.assertRaises(PermissionDenied):
            delete_export(export, actor=self.other)
        revoke_grant(self.form, self.owner, actor=self.owner, capabilities=["export_responses"])
        with self.assertRaises(PermissionDenied):
            retry_export(export, actor=self.owner)

    def test_delete_audits_and_removes_the_file_after_commit(self):
        export = self.completed()
        name = export.file.name
        self.assertTrue(self.storage.exists(name))
        revoke_grant(self.form, self.owner, actor=self.owner)

        with self.captureOnCommitCallbacks(execute=True):
            delete_export(export, actor=self.owner)

        self.assertFalse(DynamicFormExport.objects.filter(pk=export.pk).exists())
        self.assertFalse(self.storage.exists(name))
        event = DynamicFormAuditEvent.objects.get(action=AuditAction.EXPORT_DELETED)
        self.assertEqual(event.details, {"format": "csv", "scope": "all", "status": "completed"})

    def test_download_checks(self):
        export = self.completed("complete_zip")
        check_download(export, self.owner)
        self.assertTrue(can_download(export, self.owner))
        with self.assertRaises(ExportNotFound):
            check_download(export, self.other)
        export.expires_at = timezone.now() - datetime.timedelta(seconds=1)
        with self.assertRaises(ExportGone):
            check_download(export, self.owner)
        self.assertTrue(is_expired(export))
        export.refresh_from_db()
        export.file = ""
        with self.assertRaises(ExportGone):
            check_download(export, self.owner)
        queued = self.export("csv")
        with self.assertRaises(ExportNotReady):
            check_download(queued, self.owner)
        revoke_grant(self.form, self.owner, actor=self.owner, capabilities=["download_files"])
        export.refresh_from_db()
        with self.assertRaises(PermissionDenied):
            check_download(export, self.owner)
        self.assertFalse(can_download(export, self.owner))
        self.assertEqual([value for value, _label in available_formats(self.owner, self.form)], ["csv", "xlsx"])

    def test_download_needs_view_responses_too(self):
        export = self.completed("csv")
        self.assertTrue(can_download(export, self.owner))
        revoke_grant(self.form, self.owner, actor=self.owner, capabilities=["view_responses"])
        with self.assertRaisesMessage(PermissionDenied, "permission to export"):
            check_download(export, self.owner)
        self.assertFalse(can_download(export, self.owner))
        self.assertEqual(available_formats(self.owner, self.form), [])
        self.assertFalse(can_export_any(self.owner, self.form))
        self.assertFalse(can_export_any(None, self.form))
        self.assertFalse(can_run_export(None, self.form, "csv"))

    def test_status_payload_and_download_audit(self):
        export = self.completed()
        payload = status_payload(export, download_url="/x/")

        self.assertEqual(
            {
                key: payload[key]
                for key in ("status", "processed", "total", "percent", "omissions_count", "download_url")
            },
            {
                "status": "completed",
                "processed": 1,
                "total": 1,
                "percent": 100,
                "omissions_count": 0,
                "download_url": "/x/",
            },
        )
        self.assertNotIn("file", payload)
        queued = self.export("csv")
        self.assertEqual(status_payload(queued)["percent"], 0)
        queued.processed, queued.status = 1, ExportStatus.RUNNING
        self.assertEqual(status_payload(queued)["percent"], 100)
        queued.total = 0
        self.assertEqual(status_payload(queued)["percent"], 0)
        record_download(export, actor=self.owner)
        event = DynamicFormAuditEvent.objects.get(action=AuditAction.EXPORT_DOWNLOADED)
        self.assertEqual(event.details, {"format": "csv", "size": export.size, "responses": 1})
