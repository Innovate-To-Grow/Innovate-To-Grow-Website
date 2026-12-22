import base64
from io import BytesIO
from unittest.mock import patch
from urllib.parse import urlsplit

from django.contrib import admin
from django.test import override_settings
from openpyxl import load_workbook

from apps.mail.models import SmsConfig
from apps.mcp_server.models import McpApproval, McpCallLog
from apps.mcp_server.tests.helpers import make_admin, make_connection

from ..workflows import EXECUTE, PREVIEW, WorkflowTests, args


class PublicFilesAndMetadata(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)
        self.grant("read")

    @override_settings(FRONTEND_URL="https://www.example.org")
    def test_registration_qr_rendered_by_the_admin_service(self):
        for kind in ("svg", "png"):
            result = self.inspect("sms.register_qr", kind=kind)
            url = urlsplit(result["admin_url"])
            response = self.client.get(url.path + "?" + url.query)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.content, base64.b64decode(result["content_base64"]))
            self.assertIn(result["filename"], response["Content-Disposition"])
        with patch.object(admin.site._registry[SmsConfig], "has_view_permission", return_value=False):
            self.assertIn("does not allow", self.fails(PREVIEW, args("sms.register_qr", kind="svg")))

    @override_settings(FRONTEND_URL="")
    def test_absent_frontend(self):
        self.assertIn("FRONTEND_URL", self.fails(PREVIEW, args("sms.register_qr", kind="svg")))

    def test_import_workbook_has_matching_worksheets_and_values(self):
        def values(content):
            wb = load_workbook(BytesIO(content), read_only=True)
            return {ws.title: list(ws.values) for ws in wb.worksheets}

        result = self.inspect("members.template")
        response = self.client.get(urlsplit(result["admin_url"]).path)
        self.assertEqual(values(response.content), values(base64.b64decode(result["content_base64"])))

    def test_audit_records_omit_private_content_and_respect_the_same_queryset(self):
        conn = make_connection(make_admin())
        hidden = McpCallLog.objects.create(connection=conn, tool=EXECUTE, arguments={"foo": "another owner's work"})
        self.assertIn("No ", self.fails(PREVIEW, args("mcp_server.McpCallLog.records", pk=str(hidden.pk))))
        self.grant("full")
        initial = self.ok(
            EXECUTE, args("authn.ContactPhone.add", values={"phone_number": "+12095550123", "region": "1-US"})
        )
        approval = McpApproval.objects.get(pk=initial["approval_id"])
        for obj in (approval, approval.request_call, self.connection):
            name = obj._meta.label + ".records"
            row = self.inspect(name, pk=str(obj.pk))["records"][0]
            self.assertEqual(row["pk"], str(obj.pk))
            self.assertIn(f"/{obj.pk}/change/", row["admin_url"])
            self.assertFalse(
                {
                    "arguments",
                    "preview",
                    "result_summary",
                    "request_ip",
                    "redirect_uri",
                    "client_id",
                    "last_client_info",
                }
                & row.keys()
            )
            self.assertNotIn("2095550123", str(row))
            self.assertIn("read", self.fails(EXECUTE, args(name)))
