"""retry_background_job: the queue's own retry for a failed sheet sync, once per revision, never for deliveries."""

from django.contrib.admin.models import LogEntry
from django.test import override_settings

from apps.authn.models import MemberSheetSyncConfig
from apps.core.models import BackgroundJob
from apps.event.models import RegistrationSheetSyncConfig
from apps.mcp_server.models import McpCallLog, McpJobLink
from apps.mcp_server.tests.helpers import decide

from .support import JobCase, Status


class JobRetryTests(JobCase):
    def retry_arguments(self, job):
        return self.status(job)["retry_arguments"]

    def test_a_failed_sync_is_requeued_once_and_audited(self):
        job = self.job(last_error="boom")
        arguments = self.retry_arguments(job)
        preview, result = self.approved("retry_background_job", arguments)
        self.assertEqual((preview["job"]["job_id"], preview["job"]["status"]), (str(job.pk), "failed"))
        self.assertIn("Cannot be undone", preview["action"])
        job.refresh_from_db()
        self.assertEqual(job.status, Status.RETRY)
        self.assertEqual(job.last_error, "")
        self.assertEqual(result["job"]["status"], "retry")
        call = self.last_call("retry_background_job")
        self.assertEqual(call.reversibility, McpCallLog.Reversibility.IRREVERSIBLE)
        self.assertTrue(McpJobLink.objects.filter(call=call, job=job, action="retried").exists())
        self.assertTrue(LogEntry.objects.filter(object_id=str(job.pk), user=self.admin).exists())
        self.assertIn("already queued for another attempt", self.fails("retry_background_job", arguments))

    def test_an_uncertain_sheet_sync_is_safe_to_rerun(self):
        job = self.job(Status.UNCERTAIN)
        self.approved("retry_background_job", self.retry_arguments(job))
        job.refresh_from_db()
        self.assertEqual(job.status, Status.RETRY)

    def test_a_stale_revision_is_refused(self):
        job = self.job()
        arguments = self.retry_arguments(job)
        BackgroundJob.objects.filter(pk=job.pk).update(attempts=3)
        self.assertIn("changed since", self.fails("retry_background_job", arguments))
        self.assertIn("changed since", self.fails("retry_background_job", {**arguments, "revision": "made-up"}))

    def test_deliveries_and_unknown_kinds_are_refused_with_a_reason(self):
        for kind, reason in (
            ("authn.notification_email", "delivers email or SMS"),
            ("mail.sms_campaign_delivery", "delivers email or SMS"),
            ("cms.amplify_redirects", "Only Google Sheet sync jobs"),
        ):
            job = self.job(Status.UNCERTAIN, kind=kind)
            message = self.fails("retry_background_job", {"job_id": str(job.pk), "revision": "x"})
            self.assertIn(reason, message)
            job.refresh_from_db()
            self.assertEqual(job.status, Status.UNCERTAIN)
        missing = {"job_id": "1b4e28ba-2fa1-11d2-883f-0016d3cca427", "revision": "x"}
        self.assertIn("not available", self.fails("retry_background_job", missing))

    def test_queued_work_and_disabled_sync_block_a_retry(self):
        job = self.job()
        arguments = self.retry_arguments(job)
        self.job(Status.PENDING)
        self.assertIn("is already pending", self.fails("retry_background_job", arguments))
        BackgroundJob.objects.filter(status=Status.PENDING).delete()
        self.config.is_enabled = False
        self.config.save()
        self.assertIn("no longer enabled", self.fails("retry_background_job", arguments))
        self.config.is_enabled = True
        self.config.save()
        with override_settings(BACKGROUND_JOBS_ENABLED=False):
            self.assertIn("not enabled", self.fails("retry_background_job", arguments))
        job.refresh_from_db()
        self.assertEqual(job.status, Status.FAILED)

    def test_an_automatic_registration_retry_needs_both_opt_ins_and_an_unblocked_event(self):
        event = self.event()
        job = self.job(kind="event.registration_sheet_sync", payload={"event_id": str(event.pk)})
        arguments = {"job_id": str(job.pk), "revision": "x"}
        self.assertIn("campaign sends", self.fails("retry_background_job", arguments))
        self.connection.allow_delivery = True
        self.connection.save()
        RegistrationSheetSyncConfig.objects.create(event=event, state=RegistrationSheetSyncConfig.State.BLOCKED)
        self.assertIn("blocked by a conflict", self.fails("retry_background_job", arguments))
        RegistrationSheetSyncConfig.objects.filter(event=event).update(state=RegistrationSheetSyncConfig.State.RUNNING)
        self.assertIn("running now", self.fails("retry_background_job", arguments))
        RegistrationSheetSyncConfig.objects.filter(event=event).update(state=RegistrationSheetSyncConfig.State.IDLE)
        self.approved("retry_background_job", self.retry_arguments(job))
        job.refresh_from_db()
        self.assertEqual(job.status, Status.RETRY)

    def test_a_blocked_manual_registration_job_can_be_retried_with_a_fresh_review(self):
        self.connection.allow_delivery = True
        self.connection.save()
        event = self.event()
        job = self.job(kind="event.registration_sheet_sync", payload={"event_id": str(event.pk), "immediate": True})
        config = RegistrationSheetSyncConfig.objects.create(event=event)
        arguments = self.retry_arguments(job)
        decide(self.ok("retry_background_job", arguments), self.admin)
        RegistrationSheetSyncConfig.objects.filter(pk=config.pk).update(
            state=RegistrationSheetSyncConfig.State.BLOCKED, last_conflict_count=1
        )
        self.assertIn("changed since", self.fails("retry_background_job", arguments))
        self.assertEqual(BackgroundJob.objects.get(pk=job.pk).status, Status.FAILED)
        self.approved("retry_background_job", self.retry_arguments(job))
        self.assertEqual(BackgroundJob.objects.get(pk=job.pk).status, Status.RETRY)

    def test_without_the_opt_in_the_retry_is_denied(self):
        job = self.job()
        arguments = self.retry_arguments(job)
        self.connection.allow_sheet_sync = False
        self.connection.save()
        self.assertIn("Google Sheet syncs", self.fails("retry_background_job", arguments))
        self.assertEqual(McpCallLog.objects.latest("created_at").status, McpCallLog.Status.DENIED)

    def test_a_retry_is_bound_to_where_the_job_writes(self):
        job = self.job()
        arguments = self.retry_arguments(job)
        decide(self.ok("retry_background_job", arguments), self.admin)
        MemberSheetSyncConfig.objects.filter(pk=self.config.pk).update(google_sheet_id="another-sheet")
        self.assertIn("changed since", self.fails("retry_background_job", arguments))
        job.refresh_from_db()
        self.assertEqual(job.status, Status.FAILED)
