"""get_background_job_status: worker progress without private payloads, and an honest retry verdict."""

from unittest.mock import patch

from django.contrib import admin

from apps.authn.models import MemberSheetSyncConfig
from apps.core.models import BackgroundJob
from apps.event.models import Event
from apps.mcp_server.models import McpJobLink
from apps.mcp_server.tests.helpers import McpTestClient, make_admin, make_connection, make_token

from .support import SHEET_ID, JobCase, Status

EMAIL_KIND = "authn.notification_email"


class JobStatusTests(JobCase):
    def test_a_failed_member_sync_is_described_without_its_internals(self):
        job = self.job(
            last_error=f"APIError: https://sheets.googleapis.com/{SHEET_ID} denied svc@p.iam.gserviceaccount.com"
        )
        status = self.status(job)
        self.assertEqual(status["status"], "failed")
        self.assertEqual(status["label"], "Member Google Sheet sync")
        self.assertTrue(status["safe_to_retry"])
        self.assertEqual(status["retry_arguments"]["job_id"], str(job.pk))
        self.assertIsNone(status["queued_by_your_mcp_call"])
        for hidden in ("payload", "claim_token", "dedupe_key", "provider_call_started_at"):
            self.assertNotIn(hidden, status)
        self.assertNotIn("svc@", status["error"])
        self.assert_no_secret(status, self.last_call("get_background_job_status").result_summary)

    def test_restricted_changelist_also_hides_status_and_prevents_retries(self):
        job = self.job()
        args = self.status(job)["retry_arguments"]
        with patch.object(
            admin.site._registry[BackgroundJob], "get_queryset", return_value=BackgroundJob.objects.none()
        ):
            self.assertIn("not available", self.fails("get_background_job_status", {"job_id": str(job.pk)}))
            self.assertIn("not available", self.fails("retry_background_job", args))
        job.refresh_from_db()
        self.assertEqual(job.status, Status.FAILED)

    def test_each_state_says_why_it_cannot_be_retried(self):
        for state, reason in (
            (Status.SUCCEEDED, "already succeeded"),
            (Status.PROCESSING, "running now"),
            (Status.PENDING, "already queued"),
            (Status.RETRY, "another attempt"),
            (Status.CANCELLED, "cancelled"),
        ):
            status = self.status(self.job(state))
            self.assertFalse(status["safe_to_retry"])
            self.assertIn(reason, status["retry_blocked"])
            self.assertNotIn("retry_arguments", status)

    def test_other_kinds_are_redacted_and_unknown_ids_unavailable(self):
        email = self.job(kind=EMAIL_KIND, payload={"to": "someone@example.com"})
        info = self.status(email)
        self.assertFalse(info["safe_to_retry"])
        self.assertNotIn("someone@", str(info))
        message = self.fails("get_background_job_status", {"job_id": "1b4e28ba-2fa1-11d2-883f-0016d3cca427"})
        self.assertIn("not available over MCP", message)
        self.assertIn("UUID", self.fails("get_background_job_status", {"job_id": "1"}))
        refusal = self.fails("get_background_job_status", {"job_id": str(email.pk), "kind": "x"})
        self.assertIn("Unknown argument 'kind'", refusal)

    def test_the_generic_tools_never_reach_background_jobs(self):
        job = self.job()
        model = {"model": "core.BackgroundJob"}
        self.assertIn("get_background_job_status", self.fails("get_record", {**model, "pk": str(job.pk)}))
        self.assertIn("get_background_job_status", self.fails("search_records", model))
        action = {**model, "action": "retry_selected_jobs", "pks": [str(job.pk)]}
        self.assertIn("get_background_job_status", self.fails("run_admin_action", action))

    def test_a_job_from_the_owners_own_call_is_linked(self):
        result = self.approved("sync_member_sheet", self.ok("get_member_sheet_status")["sync_arguments"])[1]
        status = self.ok("get_background_job_status", {"job_id": result["job_id"]})
        link = McpJobLink.objects.get(job_id=result["job_id"])
        self.assertEqual(status["queued_by_your_mcp_call"], str(link.call_id))
        self.assertIn(status["phase"], ("waiting for the worker", "scheduled"))
        other_admin = make_admin(email="other@example.com")
        other = McpTestClient(make_token(make_connection(other_admin)))
        data, _ = other.call_json("get_background_job_status", {"job_id": result["job_id"]})
        self.assertIsNone(data["queued_by_your_mcp_call"])

    def test_a_registration_job_follows_its_event(self):
        event = self.event()
        job = self.job(kind="event.registration_sheet_sync", payload={"event_id": str(event.pk)})
        status = self.status(job)
        self.assertEqual(status["label"], "Event registration Google Sheet sync")
        self.assertIn("campaign sends and registration sheet sync", status["retry_blocked"])
        self.connection.allow_delivery = True
        self.connection.save()
        self.assertTrue(self.status(job)["safe_to_retry"])
        malformed = self.job(kind="event.registration_sheet_sync", payload={"event_id": str(SHEET_ID[:8])})
        self.assertIn("no longer exists", self.status(malformed)["retry_blocked"])

    def test_a_job_whose_event_was_deleted_is_model_level_and_blocked(self):
        self.connection.allow_delivery = True
        self.connection.save()
        event = self.event()
        job = self.job(kind="event.registration_sheet_sync", payload={"event_id": str(event.pk)})
        Event.objects.filter(pk=event.pk).delete()
        self.assertIn("no longer exists", self.status(job)["retry_blocked"])
        self.assertIn("no longer exists", self.fails("retry_background_job", {"job_id": str(job.pk), "revision": "x"}))
        self.assertEqual(str(McpJobLink(job=job, action="retried")), f"Retried job {job.pk}")

    def test_an_owner_who_may_only_view_is_told_they_cannot_retry(self):
        job = self.job()
        config_admin = type(admin.site._registry[MemberSheetSyncConfig])
        with patch.object(config_admin, "has_change_permission", return_value=False):
            status = self.status(job)
        self.assertFalse(status["safe_to_retry"])
        self.assertIn("You cannot retry it", status["retry_blocked"])
