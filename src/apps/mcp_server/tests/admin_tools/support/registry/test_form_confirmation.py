"""Exercise ordinary confirmations with the production Admin setting and the real signed-in review endpoint."""

from django.test import Client, override_settings
from django.urls import reverse

from apps.cms.models import CMSPage
from apps.event.tests.helpers import make_member
from apps.mcp_server.models import McpApproval
from apps.mcp_server.services.tools.core import approvals
from apps.mcp_server.tests.helpers import decide
from apps.projects.models import Project, Semester

from .. import make_project, make_semester
from ..workflows import EXECUTE, WorkflowTests, args


@override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
class AdminSaveConfirmation(WorkflowTests):
    access_level = "write"

    def test_write_grant_cannot_bypass_the_admin_confirmation_or_claim_self_approval(self):
        data = {"model": "projects.Semester", "values": {"year": 2034, "season": 1, "is_published": False}}
        pending = self.ok("create_record", data)
        self.assertTrue(pending["preview"]["ordinary_save"])
        self.assertTrue(pending["preview"]["form_review"]["changed_fields"])
        self.assertFalse(Semester.objects.exists())
        self.assertIn("approved", self.fails("create_record", {**data, "approved": True}))
        approval = McpApproval.objects.get()
        url = reverse(approvals.DECISION_URL, args=[approval.pk])
        approval_data = {"decision": "approve"}
        self.assertEqual(Client().post(url, approval_data).status_code, 302)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.admin)
        self.assertEqual(csrf.post(url, approval_data).status_code, 403)
        page = csrf.get(url)
        self.assertNotContains(page, 'name="confirmation_word"')
        self.assertContains(page, "Approve save")
        approval.refresh_from_db()
        self.assertTrue(approval.is_open)
        self.assertFalse(Semester.objects.exists())
        csrf.post(url, {**approval_data, "csrfmiddlewaretoken": page.context["csrf_token"]})
        approval.refresh_from_db()
        self.assertEqual(approval.status, McpApproval.Status.APPROVED)
        self.assertFalse(Semester.objects.exists())
        self.ok("create_record", data)
        self.assertEqual(Semester.objects.get().year, 2034)

    def test_ordinary_approval_cannot_be_repurposed_for_a_published_parent(self):
        self.grant("full")
        semester = make_semester(is_published=False)
        project = make_project(semester)
        data = {"model": "projects.Project", "pk": str(project.pk), "values": {"team_name": "Updated"}}
        decide(self.ok("update_record", data), self.admin)
        Semester.objects.filter(pk=semester.pk).update(is_published=True)
        self.assertIn("required access changed", self.fails("update_record", data))
        self.assertEqual(Project.objects.get().team_name, "")
        self.assertNotIn("ordinary_save", self.ok("update_record", data)["preview"])

    def test_empty_diff_bypasses_only_the_ordinary_save_prompt(self):
        semester = make_semester(is_published=False)
        data = {"model": "projects.Semester", "pk": str(semester.pk), "values": {"year": semester.year}}
        self.assertIn("record", self.ok("update_record", data))
        data["values"] = {"is_published": True}
        self.assertIn("full", self.fails("update_record", data).lower())
        self.assertFalse(McpApproval.objects.exists())

    def test_named_form_includes_last_sign_in_warning(self):
        self.grant("full")
        contact = make_member().contact_emails.get()
        params = args("authn.ContactEmail.change", pk=str(contact.pk), values={"verified": False})
        result = self.ok(EXECUTE, params)
        self.assertTrue(result["preview"]["form_review"]["warnings"])

    def test_draft_page_save_reuses_ordinary_confirmation_and_publishing_requires_full(self):
        data = {"slug": "for-review", "route": "/for-review", "title": "Original"}
        self.approved("cms_create_page", data)
        args_ = {"page_id": str(CMSPage.objects.get(slug="for-review").pk)}
        self.approved("cms_update_page", {**args_, "fields": {"title": "Revised"}})
        self.assertIn("full", self.fails("cms_update_page", {**args_, "fields": {"status": "published"}}).lower())

    def test_campaign_confirmation_reuses_admin_name_and_whitespace_rules(self):
        from datetime import timedelta

        from django.utils import timezone

        self.grant("full")
        self.client.force_login(self.admin)
        for tool in ("send_email_campaign", "send_sms_campaign"):
            with self.subTest(tool=tool):
                approval = McpApproval.objects.create(
                    tool=tool,
                    connection=self.connection,
                    expires_at=timezone.now() + timedelta(minutes=10),
                    preview={"name": "Fall   Showcase"},
                )
                url = reverse(approvals.DECISION_URL, args=[approval.pk])
                self.assertContains(self.client.get(url), "Fall   Showcase")
                for wrong in ("approve", "fall showcase"):
                    self.client.post(url, {"decision": "approve", "confirmation_word": wrong})
                    approval.refresh_from_db()
                    self.assertTrue(approval.is_open)
                self.client.post(url, {"decision": "approve", "confirmation_word": " Fall Showcase "})
                approval.refresh_from_db()
                self.assertEqual(approval.status, McpApproval.Status.APPROVED)
