from unittest.mock import patch
from urllib.parse import urlsplit

from apps.dynamic_forms.constants import ResponseStatus, ScanStatus, UploadStatus
from apps.dynamic_forms.models import DynamicFormAuditEvent
from apps.dynamic_forms.tests.admin.support.factories import admin_user, attach, file_items, grant, respond
from apps.dynamic_forms.tests.helpers import make_published_form, use_in_memory_storage

from .. import decide
from ..workflows import EXECUTE, PREVIEW, WorkflowTests, args


class UploadDownloadTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.storage = use_in_memory_storage(self)
        self.form, self.version = make_published_form(owner=self.admin, items=file_items())
        self.response = respond(self.form, self.version, {"q_title": "Wetlands"})
        self.pk = str(self.response.pk)

    def test_single_attachment_download_uses_the_originating_connection_and_audit(self):
        content = b"%PDF-1.4\nOne attachment, no ZIP archive."
        upload = attach(self.response, name="single.pdf", content=content)
        call = args("forms.download_upload", upload_id=str(upload.pk))
        proposal = self.ok(EXECUTE, call)
        self.assertEqual(proposal["status"], "approval_required")
        self.assertNotIn("One attachment, no ZIP archive.", str(proposal))
        self.assertEqual(proposal["preview"]["name"], "single.pdf")
        self.assertEqual(proposal["preview"]["response_id"], self.pk)

        result = self.finish(proposal, EXECUTE, call)
        path = urlsplit(result["download_url"]).path
        read_args = args("files.read_export", execution_call_id=result["execution_call_id"])
        self.assertEqual(self.client.get(path).status_code, 401)
        from apps.mcp_server.tests.helpers import McpTestClient, make_connection, make_token

        other_admin = admin_user("Other")
        other_token = make_token(make_connection(other_admin))
        self.assertEqual(self.client.get(path, HTTP_AUTHORIZATION=f"Bearer {other_token}").status_code, 404)
        self.assertTrue(McpTestClient(other_token).call_json(PREVIEW, read_args)[1])

        contents = self.ok(PREVIEW, read_args)
        self.assertEqual(contents["download_url"], result["download_url"])
        self.assertEqual(contents["content_type"], "application/octet-stream")
        self.assertIn("single.pdf", contents["disposition"])
        self.assertNotIn("content_base64", contents)
        self.assertFalse(DynamicFormAuditEvent.objects.filter(action="attachment_downloaded").exists())
        response = self.client.get(path, HTTP_AUTHORIZATION=f"Bearer {self.mcp.token}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), content)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertTrue(
            DynamicFormAuditEvent.objects.filter(
                actor=self.admin, action="attachment_downloaded", target_ref=upload.pk
            ).exists()
        )

        admin_path = urlsplit(result["admin_url"]).path
        self.client.force_login(other_admin)
        self.assertEqual(self.client.get(admin_path).status_code, 404)
        self.client.force_login(self.admin)
        browser_response = self.client.get(admin_path)
        self.assertEqual(browser_response.status_code, 200)
        self.assertEqual(b"".join(browser_response.streaming_content), content)

    def test_single_attachment_requires_current_file_and_download_permission(self):
        other, version = make_published_form(owner=admin_user(), items=file_items())
        foreign_upload = attach(respond(other, version))
        foreign_call = args("forms.download_upload", upload_id=str(foreign_upload.pk))
        missing_error = self.fails(
            EXECUTE, args("forms.download_upload", upload_id="00000000-0000-4000-8000-000000000000")
        )
        self.assertEqual(self.fails(EXECUTE, foreign_call), missing_error)
        grant(other, self.admin, "view_responses")
        self.fails(EXECUTE, foreign_call)
        grant(other, self.admin, "view_responses", "download_files")
        self.assertEqual(self.ok(EXECUTE, foreign_call)["status"], "approval_required")
        foreign_upload.form = self.form
        foreign_upload.save(update_fields=["form", "updated_at"])
        self.fails(EXECUTE, foreign_call)

        upload = attach(self.response)
        upload.scan_status = ScanStatus.QUARANTINED
        upload.save(update_fields=["scan_status", "updated_at"])
        self.fails(EXECUTE, args("forms.download_upload", upload_id=str(upload.pk)))
        temporary = attach(self.response, status=UploadStatus.TEMPORARY)
        self.fails(EXECUTE, args("forms.download_upload", upload_id=str(temporary.pk)))
        draft_upload = attach(respond(self.form, self.version, status=ResponseStatus.DRAFT))
        self.fails(EXECUTE, args("forms.download_upload", upload_id=str(draft_upload.pk)))
        self.fails(EXECUTE, args("forms.download_upload", upload_id="not-a-uuid"))

        removed = attach(self.response)
        removed.file.name = ""
        removed.save(update_fields=["file", "updated_at"])
        self.fails(EXECUTE, args("forms.download_upload", upload_id=str(removed.pk)))

        removed = attach(self.response)
        answers = self.response.answers
        for entry in answers["items"]:
            if entry.get("id") == "q_files":
                entry["value"] = []
                entry["files"] = []
        self.response.answers = answers
        self.response.save(update_fields=["answers"])
        self.fails(EXECUTE, args("forms.download_upload", upload_id=str(removed.pk)))

    def test_single_attachment_access_and_approval_are_rechecked(self):
        upload = attach(self.response)
        call = args("forms.download_upload", upload_id=str(upload.pk))
        proposal = self.ok(EXECUTE, call)
        decide(proposal, self.admin)
        grant(self.form, self.admin, "view_responses")
        self.fails(EXECUTE, call)

        from apps.dynamic_forms.access import grant_all

        grant_all(self.form, self.admin, granted_by=self.admin)
        second = attach(self.response, name="second.pdf")
        result = self.apply("forms.download_upload", upload_id=str(second.pk))
        path = urlsplit(result["download_url"]).path
        second.original_name = "renamed.pdf"
        second.save(update_fields=["original_name", "updated_at"])
        self.assertEqual(self.client.get(path, HTTP_AUTHORIZATION=f"Bearer {self.mcp.token}").status_code, 404)

        third = attach(self.response, name="third.pdf")
        result = self.apply("forms.download_upload", upload_id=str(third.pk))
        third.file.storage.delete(third.file.name)
        self.assertEqual(
            self.client.get(
                urlsplit(result["download_url"]).path, HTTP_AUTHORIZATION=f"Bearer {self.mcp.token}"
            ).status_code,
            404,
        )

        fourth = attach(self.response, name="directory.pdf")
        result = self.apply("forms.download_upload", upload_id=str(fourth.pk))
        with patch.object(type(fourth.file.storage), "open", side_effect=IsADirectoryError):
            response = self.client.get(
                urlsplit(result["download_url"]).path, HTTP_AUTHORIZATION=f"Bearer {self.mcp.token}"
            )
        self.assertEqual(response.status_code, 404)

    def test_single_attachment_quarantine_after_approval_and_execution(self):
        upload = attach(self.response)
        call = args("forms.download_upload", upload_id=str(upload.pk))
        proposal = self.ok(EXECUTE, call)
        decide(proposal, self.admin)
        upload.scan_status = ScanStatus.QUARANTINED
        upload.save(update_fields=["scan_status", "updated_at"])
        self.fails(EXECUTE, call)

        from apps.dynamic_forms.access import grant_all

        grant_all(self.form, self.admin, granted_by=self.admin)
        second = attach(self.response, name="second.pdf")
        result = self.apply("forms.download_upload", upload_id=str(second.pk))
        second.scan_status = ScanStatus.QUARANTINED
        second.save(update_fields=["scan_status", "updated_at"])
        path = urlsplit(result["download_url"]).path
        self.assertEqual(self.client.get(path, HTTP_AUTHORIZATION=f"Bearer {self.mcp.token}").status_code, 404)

    def test_single_attachment_download_expires_and_connection_revocation(self):
        from datetime import timedelta

        from django.utils import timezone

        from apps.mcp_server.models import McpApproval
        from apps.mcp_server.services.tools.core.approvals import APPROVAL_TTL

        upload = attach(self.response)
        result = self.apply("forms.download_upload", upload_id=str(upload.pk))
        McpApproval.objects.update(used_at=timezone.now() - APPROVAL_TTL - timedelta(seconds=1))
        path = urlsplit(result["download_url"]).path
        self.assertEqual(self.client.get(path, HTTP_AUTHORIZATION=f"Bearer {self.mcp.token}").status_code, 404)

        second = attach(self.response, name="second.pdf")
        result = self.apply("forms.download_upload", upload_id=str(second.pk))
        self.connection.revoked_at = timezone.now()
        self.connection.save(update_fields=["revoked_at"])
        path = urlsplit(result["download_url"]).path
        self.assertEqual(self.client.get(path, HTTP_AUTHORIZATION=f"Bearer {self.mcp.token}").status_code, 401)
