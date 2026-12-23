from datetime import timedelta
from unittest.mock import patch
from urllib.parse import urlsplit

from django.utils import timezone

from apps.authn.models import ContactEmail, MemberImportBatch
from apps.authn.tests.services.members.import_ import helpers
from apps.authn.tests.services.members.import_sheets import build_sheet
from apps.mcp_server.models import McpApproval, McpCallLog
from apps.mcp_server.services.operations.files import members
from apps.mcp_server.tests.helpers import decide

from ..workflows import EXECUTE, PREVIEW, WorkflowTests, args, file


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

    def test_only_owner_can_submit_an_activation_change_and_review_staff_status(self):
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
        self.assertTrue(proposal["preview"]["finish_in_admin"])
        self.assertNotIn("Changes to Admin accounts", str(proposal))
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(urlsplit(proposal["approval_url"]).path), "Changes to Admin accounts")
        target.refresh_from_db()
        self.assertTrue(target.is_active)
        receipt = self.submit(proposal)
        self.assertEqual(receipt["status"], "applied")
        self.assertEqual(receipt["outcomes"]["updated"], 1)
        target.refresh_from_db()
        self.assertFalse(target.is_active)
        self.assertNotIn("privileged_changes", str(self.inspect("members.review", pk=data["pk"])))

    def test_even_an_approved_import_cannot_be_submitted_by_the_client(self):
        data = self.stage()
        call = args("members.apply", **data)
        decide(self.ok(EXECUTE, call), self.admin)
        self.assertIn("signed-in owner", self.fails(EXECUTE, call))
        self.assertFalse(ContactEmail.objects.filter(email_address=self.email).exists())

    def test_stale_and_expired_imports_do_not_report_an_applied_result(self):
        data = self.stage()
        call = args("members.apply", **data)
        review = self.ok(EXECUTE, call)
        batch = MemberImportBatch.objects.get()
        batch.rows.update(warnings=["Review again"])
        self.assertIn("reviewed data changed", self.submit(review, fail=True))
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
