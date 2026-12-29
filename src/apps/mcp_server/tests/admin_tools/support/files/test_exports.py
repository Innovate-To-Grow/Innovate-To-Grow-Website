from base64 import b64decode
from io import BytesIO
from unittest.mock import patch
from urllib.parse import urlsplit

from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.http import FileResponse
from django.urls import reverse

from apps.cms.models import CMSPage, HeaderLink
from apps.event.models import CheckIn
from apps.event.tests.helpers import make_event
from apps.mcp_server.models import McpApproval, McpCallLog
from apps.mcp_server.services.operations.files import exports
from apps.mcp_server.tests.helpers import McpTestClient, make_admin, make_connection, make_token
from apps.projects.models import Semester

from .. import make_semester
from ..workflows import DESCRIBE, PREVIEW, WorkflowTests, args


class ExportTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.row = make_semester()
        self.fields = {"all": True, "format": "json", "columns": ["year"]}
        self.operation = "projects.Semester.export"

    def path(self, name, **params):
        return urlsplit(self.apply(name, **params)["admin_url"]).path

    def test_selected_columns_download_auth_expiry_and_revision(self):
        path = self.path(self.operation, **self.fields)
        self.assertEqual(self.client.get(path).status_code, 302)
        self.client.force_login(make_admin())
        self.assertEqual(self.client.get(path).status_code, 404)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(path).status_code, 405)
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertIn(b"2025", response.content)
        self.assertNotIn(b"is_published", response.content)
        self.assertEqual(response["Referrer-Policy"], "no-referrer")
        with patch.object(type(admin.site._registry[Semester]), "has_view_or_change_permission", return_value=False):
            self.assertEqual(self.client.get(path).status_code, 404)
        self.row.year = 2027
        self.row.save()
        self.assertEqual(self.client.get(path).status_code, 404)
        McpApproval.objects.update(arguments={"operation": "projects.Semester.export"})
        self.assertEqual(self.client.get(path).status_code, 404)

    def test_export_rejects_invalid_choices_and_stale_fields(self):
        exports.register_exports()
        self.assertIn("Give pks", self.refused(self.operation, **self.fields, pks=[str(self.row.pk)]))
        with patch.object(type(admin.site._registry[Semester]), "get_actions", return_value={}):
            self.assertIn("not available", self.refused(self.operation, **self.fields))
        with patch.object(exports, "exportable", return_value=[]):
            self.assertIn("current export columns", self.refused(self.operation, **self.fields))
        for label, banned in (
            ("authn.Member", "password"),
            ("core.BackgroundJob", "payload"),
            ("core.GoogleCredentialConfig", "credentials_json"),
            ("core.AWSCredentialConfig", "access_key_id"),
        ):
            schema = self.ok(DESCRIBE, {"operation": label + ".export"})["parameters"]
            self.assertNotIn(banned, schema["properties"]["columns"]["items"]["enum"])

    def test_approved_export_bytes_are_available_only_on_the_originating_connection(self):
        result = self.apply(self.operation, **self.fields)
        path = urlsplit(result["download_url"]).path
        call_id = result["execution_call_id"]
        args_ = {"operation": "files.read_export", "parameters": {"execution_call_id": call_id}}
        self.assertEqual(self.client.get(path).status_code, 401)
        other_token = make_token(make_connection(self.admin))
        self.assertEqual(self.client.get(path, HTTP_AUTHORIZATION=f"Bearer {other_token}").status_code, 404)
        self.assertTrue(McpTestClient(other_token).call_json(PREVIEW, args_)[1])
        auth = {"HTTP_AUTHORIZATION": f"Bearer {self.mcp.token}"}
        response = self.client.get(path, **auth)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        contents = self.ok(PREVIEW, args_)
        self.assertEqual(b64decode(contents["content_base64"]), response.content)
        self.assertEqual(McpCallLog.objects.get(tool="download_admin_export").arguments["execution_call_id"], call_id)
        self.row.year = 2027
        self.row.save()
        self.assertEqual(self.client.get(path, **auth).status_code, 404)
        self.assertIn("unavailable", self.fails(PREVIEW, args_))

    def test_streaming_export_closes_only_its_file_during_tool_read(self):
        result = self.apply(self.operation, **self.fields)
        handle = BytesIO(b"export fixture")
        response = FileResponse(handle, as_attachment=True, filename="fixture.json")
        with (
            patch("apps.mcp_server.services.operations.files.download.render_approved", return_value=response),
            patch.object(response, "close", wraps=response.close) as finish_response,
        ):
            contents = self.ok(PREVIEW, args("files.read_export", execution_call_id=result["execution_call_id"]))
        self.assertEqual(contents["download_url"], result["download_url"])
        self.assertNotIn("content_base64", contents)
        self.assertTrue(handle.closed)
        finish_response.assert_not_called()

    def test_non_generic_and_checkin_downloads(self):
        self.client.force_login(self.admin)
        CMSPage.objects.create(title="Test", route="/test", slug="test")
        check = CheckIn.objects.create(event=make_event(), name="Door")
        for name, params in (
            ("members.excel", {"pks": [str(self.admin.pk)]}),
            ("members.vcard", {"all": True}),
            ("cms.export", {"all": True}),
            ("checkin.export", {"pk": str(check.pk)}),
        ):
            with self.subTest(name=name):
                response = self.client.get(self.path(name, **params))
                self.assertIn("attachment", response["Content-Disposition"])
        with patch.object(type(admin.site._registry[CheckIn]), "has_view_permission", return_value=False):
            self.assertTrue(self.refused("checkin.export", pk=str(check.pk)))

    def test_browser_changelist_and_mcp_change_use_same_formset(self):
        ma = admin.site._registry[HeaderLink]
        obj = HeaderLink.objects.create(label="Contact", url="/contact")
        operation = "cms.HeaderLink.list_edit"
        row = {"pk": str(obj.pk), "values": {"sort_order": 4}}
        with patch.object(ma, "get_changelist_formset", wraps=ma.get_changelist_formset) as formset:
            self.assertEqual(self.apply(operation, rows=[row])["changed"], 1)
            self.client.force_login(self.admin)
            response = self.client.post(
                reverse("admin:cms_headerlink_changelist"),
                {
                    "_save": "Save",
                    "form-TOTAL_FORMS": "1",
                    "form-INITIAL_FORMS": "1",
                    "form-0-id": str(obj.pk),
                    "form-0-sort_order": "5",
                    "form-0-is_active": "on",
                },
            )
            self.assertEqual(response.status_code, 302)
            self.assertGreaterEqual(formset.call_count, 3)
        obj.refresh_from_db()
        self.assertEqual(obj.sort_order, 5)
        self.assertEqual(LogEntry.objects.filter(object_id=obj.pk, user=self.admin).count(), 2)
        self.assertIn("each row", self.refused(operation, rows=[row, row]))
        self.assertIn("editable", self.refused(operation, rows=[dict(row, values={"url": "/new"})]))
        self.assertIn(
            "refused edits", self.fails(PREVIEW, args(operation, rows=[dict(row, values={"sort_order": -1})]))
        )
