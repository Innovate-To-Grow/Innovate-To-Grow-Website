from datetime import timedelta
from unittest.mock import patch
from urllib.parse import urlsplit

from django.contrib.auth.hashers import make_password
from django.test import Client, override_settings
from django.utils import timezone

from apps.authn.models import ContactEmail, MemberImportBatch
from apps.authn.tests.services.members.import_ import helpers
from apps.authn.tests.services.members.import_sheets import build_sheet
from apps.mcp_server.models import McpApproval, McpCallLog
from apps.mcp_server.services.operations.files import members
from apps.mcp_server.tests.helpers import decide

from ..workflows import DESCRIBE, EXECUTE, PREVIEW, WorkflowTests, args, file


class ImportTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.email = "fresh@example.com"
        book = build_sheet(["Primary Email", "First Name", "Last Name"], [[self.email, "New", "Member"]])
        self.upload = {"file": file("members.xlsx", book.getvalue()), "mode": "update_existing"}

    def stage(self):
        result = self.apply("members.stage", **self.upload)
        self.assertFalse(ContactEmail.objects.filter(email_address=self.email).exists())
        self.assertEqual(MemberImportBatch.objects.get().created_by, self.admin)
        for record in (McpCallLog.objects.last(), McpApproval.objects.last()):
            self.assertNotIn(self.upload["file"]["content_base64"][:20], str(record.arguments))
        return {"pk": result["batch"], "version": result["version"]}

    def test_stage_review_then_apply(self):
        data = self.stage()
        review = self.inspect("members.review", pk=data["pk"])
        self.assertEqual(len(review["rows"]), 1)
        self.assertIn(self.email, str(review["rows"]))
        self.assertIn("choices have changed", self.refused("members.apply", **dict(data, version=data["version"] + 1)))
        self.assertIn("rows_summary", self.inspect("members.apply", **data))
        self.apply("members.apply", **data)
        self.assertTrue(ContactEmail.objects.filter(email_address=self.email).exists())
        self.assertIn("closed", self.refused("members.discard", **data))

    @override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
    def test_owner_approves_password_free_activation_before_mcp_replay(self):
        target = helpers.ImportTestCase.member("Pat", "Taylor", "pat@example.org", is_staff=True)
        values = helpers.row("pat@example.org", First_Name="Pat", Last_Name="Taylor", Active="No")
        self.upload["file"] = file("members.xlsx", helpers.workbook_bytes(helpers.HEADERS, [values]))
        data = self.stage()
        row = self.inspect("members.review", pk=data["pk"])["rows"][0]
        item = next(i for i in row["risky"][str(target.pk)] if i["code"] == "R7")
        choice = {"row": row["row"], "choice": "update", "ticks": [item["id"]]}
        data["version"] = self.apply("members.choices", rows=[choice], **data)["version"]
        call = args("members.apply", **data)
        self.assertNotIn("Changes to Admin accounts", str(self.ok(PREVIEW, call)))
        proposal = self.ok(EXECUTE, call)
        self.assertNotIn("finish_in_admin", proposal["preview"])
        self.assertNotIn("Changes to Admin accounts", str(proposal))
        self.assertTrue(self.ok(DESCRIBE, {"operation": "members.apply"})["conditional_finish_in_admin"])
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.admin)
        url = urlsplit(proposal["approval_url"]).path
        review = browser.get(url)
        self.assertContains(review, "Changes to Admin accounts")
        self.assertContains(review, 'name="confirmation_word"')
        form = {"decision": "approve", "csrfmiddlewaretoken": browser.cookies["csrftoken"].value}
        browser.post(url, {**form, "confirmation_word": "approve"})
        self.assertEqual(self.inspect("approval.status", approval_id=proposal["approval_id"])["status"], "pending")
        browser.post(url, {**form, "confirmation_word": "import"})
        target.refresh_from_db()
        self.assertTrue(target.is_active)
        self.assertEqual(self.ok(EXECUTE, call)["status"], "applied")
        status = self.inspect("approval.status", approval_id=proposal["approval_id"])
        self.assertIs(status["finish_in_admin"], False)
        self.assertEqual(status["receipt"], {"status": "applied", "outcomes": {"updated": 1}})
        target.refresh_from_db()
        self.assertFalse(target.is_active)
        self.assertNotIn("privileged_changes", str(self.inspect("members.review", pk=data["pk"])))

    def test_password_bearing_import_requires_the_browser_without_exposing_the_hash(self):
        data = self.stage()
        stored = make_password("synthetic-fixture-123!")
        MemberImportBatch.objects.filter(pk=data["pk"]).update(default_password_hash=stored)
        call = args("members.apply", **data)
        preview = self.ok(PREVIEW, call)
        self.assertTrue(preview["finish_in_admin"])
        proposal = self.ok(EXECUTE, call)
        self.assertTrue(proposal["preview"]["finish_in_admin"])
        self.assertNotIn(stored, str(preview) + str(proposal))
        self.assertIs(self.inspect("approval.status", approval_id=proposal["approval_id"])["finish_in_admin"], True)
        decide(proposal, self.admin)
        self.assertIn("signed-in owner", self.fails(EXECUTE, call))
        self.assertFalse(ContactEmail.objects.filter(email_address=self.email).exists())
        receipt = self.submit(self.ok(EXECUTE, call))
        self.assertEqual(receipt["status"], "applied")
        self.assertEqual(ContactEmail.objects.get(email_address=self.email).member.password, stored)
        self.assertFalse(MemberImportBatch.objects.get(pk=data["pk"]).default_password_hash)

    def test_a_subsequently_installed_default_password_blocks_mcp_replay(self):
        data = self.stage()
        call = args("members.apply", **data)
        decide(self.ok(EXECUTE, call), self.admin)
        MemberImportBatch.objects.filter(pk=data["pk"]).update(default_password_hash=make_password("fixture-123!"))
        self.assertIn("signed-in owner", self.fails(EXECUTE, call))
        self.assertFalse(ContactEmail.objects.filter(email_address=self.email).exists())
        self.assertTrue(self.ok(EXECUTE, call)["preview"]["finish_in_admin"])

    def test_legacy_password_free_proposal_keeps_its_browser_submission(self):
        call = args("members.apply", **self.stage())
        proposal = self.ok(EXECUTE, call)
        approval = McpApproval.objects.get(pk=proposal["approval_id"])
        approval.preview["finish_in_admin"] = True
        approval.save(update_fields=["preview"])
        self.assertIn("Do not repeat", self.ok(EXECUTE, call)["next_step"])
        self.assertEqual(self.submit(proposal)["status"], "applied")

    def test_stale_and_expired_imports_do_not_report_an_applied_result(self):
        data = self.stage()
        call = args("members.apply", **data)
        review = self.ok(EXECUTE, call)
        batch = MemberImportBatch.objects.get()
        batch.rows.update(warnings=["Review again"])
        self.assertIn("reviewed data changed", self.finish(review, EXECUTE, call, fail=True))
        self.assertEqual(self.apply("members.apply", **data)["status"], "stale")
        batch.expires_at = timezone.now() - timedelta(minutes=1)
        batch.save(update_fields=["expires_at"])
        self.assertEqual(self.inspect("members.review", pk=data["pk"])["rows"], [])
        self.assertFalse(ContactEmail.objects.filter(email_address=self.email).exists())

    def test_review_invalid_selection_save_and_discard(self):
        data = self.stage()
        self.assertIn("unknown row", self.refused("members.choices", **data, rows=[{"row": 700}]))
        result = self.apply("members.choices", **data, command="skipall")
        data["version"] = result["version"]
        self.apply("members.discard", **data)
        self.assertEqual(MemberImportBatch.objects.get().status, "discarded")
        self.assertFalse(ContactEmail.objects.filter(email_address=self.email).exists())

    def test_bad_workbook_and_repeats(self):
        for upload in (file("bad.xls", b"bogus"), file("members.xlsx", b"bogus")):
            self.assertTrue(self.refused("members.stage", **dict(self.upload, file=upload)))
        self.stage()
        self.assertIn("previously uploaded", self.refused("members.stage", **self.upload))
        with patch.object(members.views, "stage_member_upload", return_value=(None, [])):
            self.assertIn(
                "already staged", self.approved_fails(EXECUTE, args("members.stage", **self.upload, upload_anyway=True))
            )

    def test_forged_selection_and_conflicts(self):
        data = self.stage()
        with patch.object(members.views, "save_choices", side_effect=members.views.ForgedSelection("invalid choice")):
            self.assertIn("invalid choice", self.approved_fails(EXECUTE, args("members.choices", **data)))
        with patch.object(members.views, "review_sections", return_value={"problems": ["unchecked choices"]}):
            self.assertIn("unchecked choices", self.fails(PREVIEW, args("members.apply", **data)))
