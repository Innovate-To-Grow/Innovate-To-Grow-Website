"""The ``dynamic_forms.export_responses`` job through the real worker: registration, retries, state mirroring."""

from types import SimpleNamespace
from unittest.mock import patch

from django.db import OperationalError
from django.test import override_settings

from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import JobClaimLost, PermanentJobError, claim_jobs, process_claimed_job
from apps.core.services.background_jobs.registry import registered_job_kinds
from apps.dynamic_forms.constants import ExportStatus
from apps.dynamic_forms.models import DynamicFormExport
from apps.dynamic_forms.services.exports.jobs import EXPORT_JOB_KIND, EXPORT_MAX_ATTEMPTS
from apps.dynamic_forms.services.exports.jobs.errors import CANCELLED, RETRIES_EXHAUSTED, RETRYING
from apps.dynamic_forms.services.exports.jobs.handler import (
    ClaimHeartbeat,
    export_id_from,
    mirror_export_job_state,
    run_export_job,
)
from apps.dynamic_forms.tests.exports.support import ExportTestCase, publish_items, respond
from apps.dynamic_forms.tests.helpers import question

EXECUTE = "apps.dynamic_forms.services.exports.jobs.execute"
WORKER = "apps.core.services.background_jobs.worker"


@override_settings(BACKGROUND_JOBS_ENABLED=True)
class ExportJobTests(ExportTestCase):
    def setUp(self):
        super().setUp()
        version = publish_items(self.form, [question("q_title", "short_text", "Project title")])
        respond(self.form, version, {"q_title": "One"})

    def job(self, export):
        return BackgroundJob.objects.get(kind=EXPORT_JOB_KIND, dedupe_key=f"dynamic-form-export:{export.pk}")

    def run_worker(self):
        claimed = claim_jobs(batch_size=1)
        self.assertEqual(len(claimed), 1)
        process_claimed_job(claimed[0])
        return claimed[0]

    def test_the_kind_is_registered_with_importable_paths(self):
        entry = registered_job_kinds()[EXPORT_JOB_KIND]
        self.assertTrue(entry.handler.endswith("handler.run_export_job"))
        self.assertTrue(entry.state_handler.endswith("handler.mirror_export_job_state"))

    def test_the_request_enqueues_ids_only_and_the_worker_builds_it(self):
        export = self.export("xlsx")
        job = self.job(export)
        self.assertEqual(job.payload, {"export_id": str(export.pk)})
        self.assertEqual((job.max_attempts, job.priority), (EXPORT_MAX_ATTEMPTS, 90))

        self.run_worker()

        export.refresh_from_db()
        job.refresh_from_db()
        self.assertEqual((export.status, job.status), (ExportStatus.COMPLETED, BackgroundJob.Status.SUCCEEDED))

    def test_a_temporary_failure_retries_then_fails_after_the_last_attempt(self):
        export = self.export("csv")
        with (
            patch(f"{EXECUTE}.build_artifact", side_effect=OperationalError("db gone")),
            self.assertLogs(WORKER, "ERROR"),
        ):
            self.run_worker()
            export.refresh_from_db()
            job = self.job(export)
            self.assertEqual((job.status, export.status, export.error), ("retry", ExportStatus.QUEUED, RETRYING))
            for _attempt in range(EXPORT_MAX_ATTEMPTS - 1):
                BackgroundJob.objects.filter(pk=job.pk).update(available_at=job.created_at)
                self.run_worker()
        export.refresh_from_db()
        job.refresh_from_db()
        self.assertEqual((job.status, export.status, export.error), ("failed", ExportStatus.FAILED, RETRIES_EXHAUSTED))

    def test_a_permanent_failure_keeps_the_exports_own_message(self):
        export = self.export("csv")
        with (
            patch(f"{EXECUTE}.build_artifact", side_effect=KeyError("x")),
            self.assertLogs(EXECUTE, "ERROR"),
            self.assertLogs(WORKER, "ERROR"),
        ):
            self.run_worker()
        export.refresh_from_db()
        self.assertEqual((self.job(export).status, export.error), ("failed", "The export could not be created."))

    def test_invalid_payloads_and_lost_claims(self):
        self.assertIsNone(export_id_from({"export_id": "nope"}))
        self.assertIsNone(export_id_from(None))
        with self.assertRaises(PermanentJobError):
            run_export_job(SimpleNamespace(payload={}))
        export = self.export("csv")
        job = self.job(export)
        with self.assertRaises(JobClaimLost):
            ClaimHeartbeat(job)()

    def test_a_job_for_a_deleted_export_finishes_quietly(self):
        export = self.export("csv")
        DynamicFormExport.objects.filter(pk=export.pk).delete()
        self.run_worker()
        self.assertEqual(self.job(export).status, BackgroundJob.Status.SUCCEEDED)

    def test_the_state_mirror_ignores_finished_exports_and_maps_cancellation(self):
        export = self.export("csv")
        mirror_export_job_state(
            SimpleNamespace(status=BackgroundJob.Status.CANCELLED, payload={"export_id": str(export.pk)})
        )
        export.refresh_from_db()
        self.assertEqual((export.status, export.error), (ExportStatus.FAILED, CANCELLED))
        mirror_export_job_state(
            SimpleNamespace(status=BackgroundJob.Status.RETRY, payload={"export_id": str(export.pk)})
        )
        mirror_export_job_state(
            SimpleNamespace(status=BackgroundJob.Status.SUCCEEDED, payload={"export_id": str(export.pk)})
        )
        mirror_export_job_state(SimpleNamespace(status=BackgroundJob.Status.FAILED, payload={"export_id": "x"}))
        mirror_export_job_state(
            SimpleNamespace(status=BackgroundJob.Status.FAILED, payload={"export_id": str(self.form.pk)})
        )
        export.refresh_from_db()
        self.assertEqual(export.status, ExportStatus.FAILED)
