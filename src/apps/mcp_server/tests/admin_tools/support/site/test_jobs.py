from unittest.mock import patch
from urllib.parse import urlsplit

from django.test import override_settings

from apps.authn.models import MemberSheetSyncConfig
from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import PermanentJobError
from apps.event.models import EventRegistration
from apps.event.services.ticket.jobs import send_ticket_email_job, ticket_delivery_revision
from apps.event.tests.helpers import make_event, make_member, make_registration, make_ticket
from apps.mcp_server.models import McpApproval, McpCallLog, McpJobLink
from apps.mcp_server.services.operations.protected import jobs

from .. import decide
from ..workflows import EXECUTE, WorkflowTests, args

Status = BackgroundJob.Status


@override_settings(BACKGROUND_JOBS_ENABLED=True)
class JobTests(WorkflowTests):
    def job(self, kind="mail.inbox_poll", state=Status.FAILED, key=""):
        job = BackgroundJob.objects.create(
            kind=kind, status=state, attempts=1, dedupe_key=key, payload={"secret": "private"}
        )
        return str(job.pk)

    def test_job_search_accepts_the_dedupe_key_and_withholds_raw_worker_error(self):
        key = "sample-job-dedupe-identifier"
        pk = self.job(key=key)
        BackgroundJob.objects.filter(pk=pk).update(last_error="raw fixture provider diagnostic")
        found = self.inspect("core.BackgroundJob.records", query=key)
        self.assertEqual([row["pk"] for row in found["records"]], [pk])
        self.assertNotIn(key, str(found))
        self.assertNotIn(key, str(list(McpCallLog.objects.values_list("arguments", flat=True))))
        not_found = self.inspect("core.BackgroundJob.records", query="raw fixture provider diagnostic")
        self.assertEqual(not_found["records"], [])

    def test_mixed_retry_matches_action_and_rechecks_initially_skipped_rows(self):
        from django.db import transaction

        from ..actions.browser import post_selection

        failed = self.job(key="failed")
        waiting = self.job(key="waiting", state=Status.PENDING)
        ids = [failed, waiting]
        self.client.force_login(self.admin)
        rows = BackgroundJob.objects.filter(pk__in=ids)

        def read():
            return sorted(rows.values_list("dedupe_key", "status"))

        with transaction.atomic():
            post_selection(self.client, "retry_selected_jobs", list(rows))
            expected = read()
            transaction.set_rollback(True)
        call = args("jobs.retry", pks=ids)
        decision = self.ok(EXECUTE, call)
        self.assertEqual(decision["preview"]["skipped"], [waiting])
        decide(decision, self.admin)
        rows.filter(pk=waiting).update(status=Status.FAILED)
        self.assertIn("changed", self.fails(EXECUTE, call))
        self.assertEqual(rows.filter(status=Status.FAILED).count(), 2)
        rows.filter(pk=waiting).update(status=Status.PENDING)
        result = self.apply("jobs.retry", pks=ids)
        self.assertEqual(result["queued"], [failed])
        self.assertEqual(result["skipped"], [waiting])
        self.assertEqual(read(), expected)

    def test_retry_check_and_rejection_cases(self):
        self.assertIn("Only failed", self.refused("jobs.retry", pks=[self.job(state=Status.PENDING)]))
        self.assertIn("unrecognized", self.refused("jobs.retry", pks=[self.job(kind="other")]))
        pk = self.job(key="same")
        with override_settings(BACKGROUND_JOBS_ENABLED=False):
            self.assertIn("not available", self.refused("jobs.retry", pks=[pk]))
        BackgroundJob.objects.filter(pk=pk).update(status=Status.RETRY)
        self.assertIn("Only failed", self.refused("jobs.retry", pks=[pk]))
        with patch.object(jobs, "retry_job", return_value=False):
            self.assertIn("changed", self.approved_fails(EXECUTE, args("jobs.retry", pks=[self.job(key="changed")])))

    def test_delivery_opt_in_and_duplicate_risk(self):
        pk = self.job(kind="mail.email_recipient", state=Status.UNCERTAIN)
        self.assertNotIn("private", str(self.ok("get_background_job_status", {"job_id": pk})))
        self.assertIn("delivery opt-in", self.refused("jobs.retry", pks=[pk]))
        self.opt_in()
        data = args("jobs.retry", pks=[pk])
        review, result = self.approved(EXECUTE, data)
        self.assertTrue(review["duplicate_risk"])
        self.assertEqual(result["queued"], [pk])
        self.assertEqual(BackgroundJob.objects.get(pk=pk).status, Status.RETRY)
        self.assertTrue(McpJobLink.objects.filter(job_id=pk).exists())

    def test_sheet_job_rechecks_destination_and_opt_in(self):
        MemberSheetSyncConfig.objects.create(is_enabled=True, google_sheet_id="a" * 40)
        BackgroundJob.objects.all().delete()
        pk = self.job(kind="authn.member_sheet_sync")
        self.assertTrue(self.refused("jobs.retry", pks=[pk]))
        self.opt_in()
        self.assertEqual(self.apply("jobs.retry", pks=[pk])["queued"], [pk])

    def ticket(self):
        event = make_event()
        return make_registration(make_member(), event, make_ticket(event), attendee_email="original@example.org")

    def test_ticket_retry_checks_recipient_at_approval_and_again_at_delivery(self):
        self.opt_in()
        registration = self.ticket()
        pk = self.job(kind="event.ticket_email")
        payload = {"registration_id": str(registration.pk)}
        BackgroundJob.objects.filter(pk=pk).update(payload=payload)
        request = args("jobs.retry", pks=[pk])
        decision = self.ok(EXECUTE, request)
        self.assertNotIn(registration.attendee_email, str(decision))
        decide(decision, self.admin)
        rows = EventRegistration.objects.filter(pk=registration.pk)
        rows.update(attendee_email="updated@example.org")
        self.assertIn("changed", self.fails(EXECUTE, request))
        job = BackgroundJob.objects.get(pk=pk)
        self.assertEqual((job.status, job.payload), (Status.FAILED, payload))
        self.assertEqual(self.apply("jobs.retry", pks=[pk])["queued"], [pk])
        job.refresh_from_db()
        registration.refresh_from_db()
        self.assertEqual(job.payload, {**payload, "delivery_revision": ticket_delivery_revision(registration)})
        rows.update(attendee_email="later@example.org")
        with patch("apps.event.services.ticket.mail.send_ticket_email") as send:
            with self.assertRaisesMessage(PermanentJobError, "changed"):
                send_ticket_email_job(job)
            send.assert_not_called()

    def test_ticket_retry_refuses_missing_registration_and_never_replaces_a_stale_revision(self):
        self.opt_in()
        pk = self.job(kind="event.ticket_email")
        self.assertIn("registration_id", self.refused("jobs.retry", pks=[pk]))
        payload = {"registration_id": str(self.ticket().pk), "delivery_revision": "old"}
        BackgroundJob.objects.filter(pk=pk).update(payload=payload)
        self.assertIn("changed", self.refused("jobs.retry", pks=[pk]))
        self.assertEqual(BackgroundJob.objects.get(pk=pk).payload, payload)

    @override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
    def test_failed_and_uncertain_ticket_jobs_require_duplicate_risk_confirmation(self):
        registration = self.ticket()
        revision = ticket_delivery_revision(registration)
        for initial in (Status.FAILED, Status.UNCERTAIN):
            with self.subTest(initial=initial):
                pk = self.job(kind="event.ticket_email", state=initial, key=initial)
                payload = {"registration_id": str(registration.pk), "delivery_revision": revision, "secret": "private"}
                BackgroundJob.objects.filter(pk=pk).update(payload=payload)
                self.connection.allow_delivery = False
                self.connection.save(update_fields=["allow_delivery"])
                self.assertIn("delivery opt-in", self.refused("jobs.retry", pks=[pk]))
                self.opt_in()
                request = args("jobs.retry", pks=[pk])
                response = self.ok(EXECUTE, request)
                self.assertTrue(response["preview"]["duplicate_risk"])
                url = urlsplit(response["approval_url"]).path
                self.client.force_login(self.admin)
                self.assertContains(self.client.get(url), "retry with duplicate risk")
                for word in ("", "approve"):
                    self.client.post(url, {"decision": "approve", "confirmation_word": word})
                    self.assertEqual(McpApproval.objects.get(pk=response["approval_id"]).status, "pending")
                    self.assertEqual(BackgroundJob.objects.get(pk=pk).status, initial)
                self.client.post(url, {"decision": "approve", "confirmation_word": "retry with duplicate risk"})
                self.assertEqual(BackgroundJob.objects.get(pk=pk).status, initial)
                self.assertEqual(self.ok(EXECUTE, request)["queued"], [pk])
                job = BackgroundJob.objects.get(pk=pk)
                self.assertEqual((job.status, job.attempts, job.payload), (Status.RETRY, 1, payload))
