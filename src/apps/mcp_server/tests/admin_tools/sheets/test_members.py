"""get_member_sheet_status and sync_member_sheet: status without member data, one queued job per approved revision."""

from django.contrib.admin.models import LogEntry
from django.test import override_settings

from apps.authn.models import Member, MemberSheetSyncConfig, MemberSheetSyncLog
from apps.authn.services.members.sheet_sync.scheduler import MEMBER_SHEET_JOB_KIND
from apps.core.models import BackgroundJob
from apps.mcp_server.models import McpCallLog, McpJobLink
from apps.mcp_server.tests.helpers import decide

from .support import SHEET_ID, SheetCase


class MemberSheetTests(SheetCase):
    def setUp(self):
        super().setUp()
        Member.objects.create_user(email="private.person@example.com", password="pw-1234567!", first_name="Zed")
        self.config = MemberSheetSyncConfig.objects.create(
            is_enabled=True, google_sheet_id=SHEET_ID, worksheet_gid=7, sync_error=f"403 on {SHEET_ID} for a@b.co"
        )
        BackgroundJob.objects.filter(kind=MEMBER_SHEET_JOB_KIND).delete()  # member saves may queue an auto sync

    def status(self):
        return self.ok("get_member_sheet_status")

    def test_status_shows_impact_without_member_data_or_ids(self):
        status = self.status()
        self.assertTrue(status["configured"])
        self.assertEqual(status["impact"]["rows_to_write"], Member.objects.count())
        self.assertTrue(status["impact"]["clears_worksheet"])
        self.assertEqual(status["last_error"], "403 on [id] for [address]")
        self.assertIn("revision", status["sync_arguments"])
        self.assertNotIn("private.person", str(status))
        self.assertNotIn("Zed", str(status))
        self.assert_no_secret(status, self.last_call("get_member_sheet_status").result_summary)

    def test_sync_queues_one_linked_job_and_refuses_a_replay(self):
        arguments = self.status()["sync_arguments"]
        jobs = BackgroundJob.objects.count()
        preview, result = self.approved("sync_member_sheet", arguments)
        self.assertEqual((preview["rows_to_write"], preview["sheet"]), (Member.objects.count(), "…heet"))
        self.assertIn("Cannot be undone", preview["action"])
        self.assertNotIn("private.person", str(preview))
        self.assertEqual(McpCallLog.objects.filter(status=McpCallLog.Status.APPROVAL_REQUIRED).count(), 1)
        self.assertEqual(result["status"], "queued")
        self.assertEqual(BackgroundJob.objects.count(), jobs + 1)
        job = BackgroundJob.objects.get(kind=MEMBER_SHEET_JOB_KIND)
        self.assertEqual(result["job_id"], str(job.pk))
        call = self.last_call("sync_member_sheet")
        self.assertEqual(call.reversibility, McpCallLog.Reversibility.IRREVERSIBLE)
        self.assertIn("Cannot be undone", call.side_effects)
        self.assertTrue(McpJobLink.objects.filter(call=call, job=job, action="queued").exists())
        self.assertTrue(LogEntry.objects.filter(object_id=str(self.config.pk), user=self.admin).exists())
        self.assertFalse(MemberSheetSyncLog.objects.exists())  # the worker writes the sheet, not this call

        self.assertIn("already pending", self.fails("sync_member_sheet", arguments))
        self.assertIn("already pending", self.status()["blocked"])
        self.assertEqual(BackgroundJob.objects.filter(kind=MEMBER_SHEET_JOB_KIND).count(), 1)

    def test_a_changed_destination_needs_a_new_status_but_new_members_do_not(self):
        arguments = self.status()["sync_arguments"]
        decide(self.ok("sync_member_sheet", arguments), self.admin)
        MemberSheetSyncConfig.objects.filter(pk=self.config.pk).update(worksheet_gid=8)
        self.assertIn("changed since", self.fails("sync_member_sheet", arguments))  # even once approved
        self.assertFalse(BackgroundJob.objects.filter(kind=MEMBER_SHEET_JOB_KIND).exists())
        arguments = self.status()["sync_arguments"]
        Member.objects.create_user(email="new@example.com", password="pw-1234567!")
        BackgroundJob.objects.filter(kind=MEMBER_SHEET_JOB_KIND).delete()
        self.assertEqual(self.approved("sync_member_sheet", arguments)[1]["rows_to_write"], Member.objects.count())

    def test_unconfigured_disabled_and_jobless_servers_are_blocked(self):
        MemberSheetSyncConfig.objects.update(is_enabled=False)
        status = self.status()
        self.assertFalse(status["configured"])
        self.assertIn("not enabled", status["blocked"])
        self.assertIn("not enabled", self.fails("sync_member_sheet", {"revision": "x"}))
        MemberSheetSyncConfig.objects.update(is_enabled=True, google_sheet_id="")
        self.assertIn("No Google Sheet", self.status()["blocked"])
        MemberSheetSyncConfig.objects.update(google_sheet_id=SHEET_ID)
        with override_settings(BACKGROUND_JOBS_ENABLED=False):
            self.assertIn("Background jobs", self.status()["blocked"])

    def test_arguments_are_exact(self):
        self.assertIn("takes no arguments", self.fails("get_member_sheet_status", {"sheet": "x"}))
        arguments = self.status()["sync_arguments"]
        refusal = self.fails("sync_member_sheet", {**arguments, "google_sheet_id": "x"})
        self.assertIn("Unknown argument 'google_sheet_id'", refusal)

    def test_generic_admin_action_cannot_write_the_sheet(self):
        member = Member.objects.first()
        arguments = {"model": "authn.Member", "action": "sync_all_members_to_sheet", "pks": [str(member.pk)]}
        self.assertIn("use sync_member_sheet", self.fails("run_admin_action", arguments))
        described = self.ok("describe_model", {"model": "authn.Member"})
        self.assertNotIn("sync_all_members_to_sheet", {action["name"] for action in described["actions"]})
        # D-6: the sync settings are readable, never writable, over MCP.
        edit = {"model": "authn.MemberSheetSyncConfig", "pk": str(self.config.pk), "values": {"google_sheet_id": "x"}}
        self.assertIn("read-only over MCP", self.fails("update_record", edit))
        self.config.refresh_from_db()
        self.assertEqual(self.config.google_sheet_id, SHEET_ID)
