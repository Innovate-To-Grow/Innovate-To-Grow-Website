"""The retention rules, one at a time and through ``run_cleanup`` (counts only; dry run changes nothing)."""

import datetime
from unittest.mock import patch

from django.utils import timezone

from apps.core.models import BackgroundJob
from apps.dynamic_forms.constants import ExportStatus, LifecycleState, ResponseStatus, UploadStatus
from apps.dynamic_forms.models import (
    DynamicForm,
    DynamicFormAuditEvent,
    DynamicFormExport,
    DynamicFormResponse,
    DynamicFormUpload,
)
from apps.dynamic_forms.services.exports.jobs import EXPORT_JOB_KIND
from apps.dynamic_forms.services.exports.jobs.errors import STALLED
from apps.dynamic_forms.services.exports.jobs.execute import execute_export
from apps.dynamic_forms.services.exports.upkeep import empty_result, run_cleanup, summary_lines
from apps.dynamic_forms.services.exports.upkeep.batches import _delete_batch, delete_in_batches
from apps.dynamic_forms.services.lifecycle.audit import record
from apps.dynamic_forms.tests.exports.support import ExportTestCase, attach_upload, publish_items, respond
from apps.dynamic_forms.tests.helpers import make_form, make_member, question

DAY = datetime.timedelta(days=1)
HOUR = datetime.timedelta(hours=1)


def backdate(model, pk, **fields):
    model.objects.filter(pk=pk).update(**fields)


class CleanupTests(ExportTestCase):
    def setUp(self):
        super().setUp()
        self.now = timezone.now()
        self.version = publish_items(
            self.form, [question("q_file", "file_upload", "File", config={"allowed_types": ["pdf"]})]
        )
        self.response = respond(self.form, self.version, {})

    def upload(self, status, created_days_ago=0, expires_in=None):
        upload = attach_upload(self.response, "q_file", "a.pdf", status=status)
        DynamicFormUpload.objects.filter(pk=upload.pk).update(
            response=None if status != UploadStatus.ATTACHED else self.response,
            created_at=self.now - created_days_ago * DAY,
            expires_at=None if expires_in is None else self.now + expires_in,
        )
        return upload

    def test_uploads(self):
        expired = self.upload(UploadStatus.TEMPORARY, expires_in=-datetime.timedelta(minutes=1))
        undated = self.upload(UploadStatus.TEMPORARY, created_days_ago=2)
        fresh = self.upload(UploadStatus.TEMPORARY, expires_in=datetime.timedelta(hours=3))
        rejected_old = self.upload(UploadStatus.REJECTED, created_days_ago=2)
        rejected_new = self.upload(UploadStatus.REJECTED)
        attached = self.upload(UploadStatus.ATTACHED, created_days_ago=400)

        self.assertEqual(run_cleanup(now=self.now, dry_run=True)["temporary_uploads"], 2)
        self.assertEqual(DynamicFormUpload.objects.count(), 6)
        with self.captureOnCommitCallbacks(execute=True):
            result = run_cleanup(now=self.now)

        self.assertEqual((result["temporary_uploads"], result["rejected_uploads"]), (2, 1))
        remaining = set(DynamicFormUpload.objects.values_list("pk", flat=True))
        self.assertEqual(remaining, {fresh.pk, rejected_new.pk, attached.pk})
        self.assertFalse(self.storage.exists(expired.file.name))
        self.assertFalse(self.storage.exists(undated.file.name))
        self.assertTrue(self.storage.exists(fresh.file.name))
        self.assertNotIn(rejected_old.pk, remaining)

    def test_exports(self):
        done = self.export("csv")
        execute_export(done.pk)
        done.refresh_from_db()
        name = done.file.name
        backdate(DynamicFormExport, done.pk, expires_at=self.now - DAY)
        stalled = self.export("csv")
        backdate(DynamicFormExport, stalled.pk, updated_at=self.now - 2 * DAY)
        # A running export writes progress every few seconds: an hour of silence means its runner died.
        dead = self.export("csv")
        backdate(DynamicFormExport, dead.pk, status=ExportStatus.RUNNING, updated_at=self.now - 2 * HOUR)
        alive = self.export("csv")
        backdate(DynamicFormExport, alive.pk, status=ExportStatus.RUNNING, updated_at=self.now - HOUR / 2)
        # A queued one may wait behind other jobs for longer.
        waiting = self.export("csv")
        backdate(DynamicFormExport, waiting.pk, updated_at=self.now - 2 * HOUR)
        old_failed = self.export("csv")
        backdate(DynamicFormExport, old_failed.pk, status=ExportStatus.FAILED, completed_at=self.now - 91 * DAY)
        old_expired = self.export("csv")
        backdate(DynamicFormExport, old_expired.pk, status=ExportStatus.EXPIRED, created_at=self.now - 91 * DAY)
        old_job = BackgroundJob.objects.create(
            kind=EXPORT_JOB_KIND,
            dedupe_key="dynamic-form-export:old",
            status="succeeded",
            completed_at=self.now - 8 * DAY,
        )
        BackgroundJob.objects.create(kind=EXPORT_JOB_KIND, dedupe_key="dynamic-form-export:new", status="succeeded")

        result = run_cleanup(now=self.now)

        self.assertEqual(
            {key: result[key] for key in ("stalled_exports", "expired_exports", "export_rows", "export_jobs")},
            {"stalled_exports": 2, "expired_exports": 1, "export_rows": 2, "export_jobs": 1},
        )
        done.refresh_from_db()
        stalled.refresh_from_db()
        self.assertEqual((done.status, done.file.name), (ExportStatus.EXPIRED, ""))
        self.assertFalse(self.storage.exists(name))
        self.assertEqual((stalled.status, stalled.error), (ExportStatus.FAILED, STALLED))
        self.assertEqual(DynamicFormExport.objects.get(pk=waiting.pk).status, ExportStatus.QUEUED)
        self.assertEqual(DynamicFormExport.objects.get(pk=dead.pk).status, ExportStatus.FAILED)
        self.assertEqual(DynamicFormExport.objects.get(pk=alive.pk).status, ExportStatus.RUNNING)
        self.assertFalse(DynamicFormExport.objects.filter(pk__in=[old_failed.pk, old_expired.pk]).exists())
        self.assertFalse(BackgroundJob.objects.filter(pk=old_job.pk).exists())
        self.assertEqual(run_cleanup(now=self.now), empty_result())

    def test_expiry_runs_in_batches(self):
        for _index in range(2):
            export = self.export("csv")
            execute_export(export.pk)
            backdate(DynamicFormExport, export.pk, expires_at=self.now - DAY)
        with patch("apps.dynamic_forms.services.exports.upkeep.exports.BATCH_SIZE", 1):
            self.assertEqual(run_cleanup(now=self.now)["expired_exports"], 2)

    def test_drafts_and_audit_events(self):
        old = respond(self.form, self.version, {}, status=ResponseStatus.DRAFT, number=None, member=self.owner)
        backdate(DynamicFormResponse, old.pk, updated_at=self.now - 91 * DAY)
        member = make_member(email="drafter@example.com")
        recent = respond(self.form, self.version, {}, status=ResponseStatus.DRAFT, number=None, member=member)
        closing = {
            "archived": {"lifecycle_state": LifecycleState.ARCHIVED, "archived_at": self.now - 31 * DAY},
            "closed": {"lifecycle_state": LifecycleState.CLOSED, "closed_at": self.now - 31 * DAY},
            "deadline": {"closes_at": self.now - 31 * DAY},
            "recently closed": {"lifecycle_state": LifecycleState.CLOSED, "closed_at": self.now - 5 * DAY},
        }
        for title, fields in closing.items():
            form = make_form(owner=self.owner, title=title)
            version = publish_items(form, [question("q_x", "short_text", "X")])
            respond(form, version, {}, status=ResponseStatus.DRAFT, number=None, member=self.owner)
            DynamicForm.objects.filter(pk=form.pk).update(**fields)
        ancient = record("form_created", actor=self.owner, form=self.form)
        DynamicFormAuditEvent.objects.filter(pk=ancient.pk).update(created_at=self.now - 731 * DAY)
        kept = DynamicFormAuditEvent.objects.count() - 1

        dry = run_cleanup(now=self.now, dry_run=True)
        result = run_cleanup(now=self.now)

        self.assertEqual((dry["response_drafts"], dry["audit_events"]), (4, 1))
        self.assertEqual((result["response_drafts"], result["audit_events"]), (4, 1))
        drafts = DynamicFormResponse.objects.filter(status=ResponseStatus.DRAFT)
        self.assertEqual(set(drafts.values_list("form__title", flat=True)), {"Project Proposal", "recently closed"})
        self.assertTrue(drafts.filter(pk=recent.pk).exists())
        self.assertEqual(DynamicFormAuditEvent.objects.count(), kept)

    def test_stop_requests_and_summary(self):
        for _index in range(3):
            self.upload(UploadStatus.TEMPORARY, created_days_ago=2)
        queryset = DynamicFormUpload.objects.filter(status=UploadStatus.TEMPORARY)
        self.assertEqual(delete_in_batches(queryset, batch_size=2, should_stop=lambda: True), 2)
        self.upload(UploadStatus.TEMPORARY, created_days_ago=2)
        self.assertEqual(delete_in_batches(queryset, batch_size=1), 2)
        # A batch re-checks its rows under lock: one that no longer matches (attached meanwhile) stays.
        listed = self.upload(UploadStatus.TEMPORARY, created_days_ago=2)
        DynamicFormUpload.objects.filter(pk=listed.pk).update(status=UploadStatus.ATTACHED, response=self.response)
        self.assertEqual(_delete_batch(queryset, [listed.pk]), 0)
        self.assertTrue(DynamicFormUpload.objects.filter(pk=listed.pk).exists())
        self.assertEqual(run_cleanup(now=self.now, should_stop=lambda: True), empty_result())
        lines = summary_lines({**empty_result(), "temporary_uploads": 1})
        self.assertEqual(lines[0], "expired temporary uploads deleted: 1")
        self.assertEqual(len(lines), 8)
