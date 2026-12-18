"""The Exports list and detail page, the status JSON, the download, retry and delete."""

import datetime

from django.contrib.admin import site
from django.urls import resolve
from django.utils import timezone

from apps.core.services.request_limits.classification.scopes import classify_route
from apps.dynamic_forms.access import grant_all, revoke_grant, set_grant
from apps.dynamic_forms.constants import AuditAction, ExportStatus
from apps.dynamic_forms.models import DynamicFormAuditEvent, DynamicFormExport
from apps.dynamic_forms.services.exports.jobs.execute import execute_export
from apps.dynamic_forms.tests.exports.support import read_zip
from apps.dynamic_forms.tests.helpers import make_admin

from .cases import ExportAdminCase, export_url


class ExportPagesTests(ExportAdminCase):
    def completed(self, fmt="csv", actor=None):
        export = self.export(fmt, actor=actor)
        execute_export(export.pk)
        export.refresh_from_db()
        return export

    def test_the_list_shows_only_my_exports_of_forms_i_may_still_export(self):
        mine = self.completed("complete_zip")
        other = make_admin(email="other@example.com")
        set_grant(self.form, other, ["view_responses", "export_responses"], granted_by=self.owner)
        theirs = self.export("csv", actor=other)

        page = self.client.get(export_url("changelist"))

        self.assertContains(page, export_url("change", mine))
        self.assertNotContains(page, "data-export-actions")
        self.assertNotContains(page, str(theirs.pk))
        self.assertContains(page, export_url("download", mine))
        self.assertContains(page, "Export responses")
        actions = site._registry[DynamicFormExport].get_actions(page.wsgi_request)
        self.assertFalse({"export_data", "delete_selected"} & set(actions))
        revoke_grant(self.form, self.owner, actor=self.owner, capabilities=["download_files"])
        page = self.client.get(export_url("changelist"))
        self.assertNotContains(page, export_url("download", mine))
        revoke_grant(self.form, self.owner, actor=self.owner)
        self.assertNotContains(self.client.get(export_url("changelist")), export_url("change", mine))

    def test_the_detail_page_has_progress_and_actions(self):
        queued = self.export("csv")
        page = self.client.get(export_url("change", queued))
        self.assertContains(page, f'data-export-status-url="{export_url("status", queued)}"')
        self.assertContains(page, "data-export-actions")
        self.assertContains(page, "dynamic_forms/js/exports/status.js")
        self.assertNotContains(page, export_url("retry", queued))
        DynamicFormExport.objects.filter(pk=queued.pk).update(
            status=ExportStatus.FAILED, error="Permission was revoked."
        )
        page = self.client.get(export_url("change", queued))
        self.assertContains(page, export_url("retry", queued))
        self.assertContains(page, "Permission was revoked.")
        done = self.completed("complete_zip")
        page = self.client.get(export_url("change", done))
        self.assertContains(page, export_url("download", done), count=2)
        self.assertContains(page, done.filename)
        other = make_admin(email="other@example.com")
        self.client.force_login(other)
        self.assertNotEqual(self.client.get(export_url("change", done)).status_code, 200)

    def test_status_json(self):
        export = self.completed()
        response = self.client.get(export_url("status", export))
        self.assertIn("private, no-store", response["Cache-Control"])
        payload = response.json()
        self.assertEqual((payload["status"], payload["percent"]), ("completed", 100))
        self.assertEqual(payload["download_url"], export_url("download", export))
        self.assertContains(self.client.get(export_url("changelist")), payload["expires_display"])
        self.assertNotIn("storage", str(payload))
        revoke_grant(self.form, self.owner, actor=self.owner, capabilities=["view_responses"])
        self.assertEqual(self.client.get(export_url("status", export)).status_code, 404)
        self.assertEqual(self.client.get(export_url("download", export)).status_code, 403)
        grant_all(self.form, self.owner)
        revoke_grant(self.form, self.owner, actor=self.owner, capabilities=["export_responses"])
        self.assertEqual(self.client.get(export_url("status", export)).status_code, 404)
        self.client.force_login(make_admin(email="other@example.com"))
        self.assertEqual(self.client.get(export_url("status", export)).status_code, 404)

    def test_download(self):
        export = self.completed("complete_zip")
        response = self.client.get(export_url("download", export))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/zip")
        self.assertIn(f'attachment; filename="{export.filename}"', response["Content-Disposition"])
        self.assertIn("private, no-store", response["Cache-Control"])
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["Content-Security-Policy"], "sandbox; default-src 'none'")
        self.assertEqual(response["Referrer-Policy"], "no-referrer")
        self.assertIn("Attachments/0001_Guest/Plan.pdf", read_zip(b"".join(response.streaming_content)).namelist())
        event = DynamicFormAuditEvent.objects.get(action=AuditAction.EXPORT_DOWNLOADED)
        self.assertEqual(event.target_ref, export.pk)

    def test_download_refusals(self):
        export = self.completed("complete_zip")
        revoke_grant(self.form, self.owner, actor=self.owner, capabilities=["download_files"])
        self.assertEqual(self.client.get(export_url("download", export)).status_code, 403)
        grant_all(self.form, self.owner)
        self.storage.delete(export.file.name)
        self.assertEqual(self.client.get(export_url("download", export)).status_code, 410)
        DynamicFormExport.objects.filter(pk=export.pk).update(expires_at=timezone.now() - datetime.timedelta(minutes=1))
        self.assertContains(self.client.get(export_url("download", export)), "expired", status_code=410)
        queued = self.export("csv")
        self.assertContains(self.client.get(export_url("download", queued)), "not ready", status_code=409)
        for name in ("download", "status"):
            self.assertEqual(self.client.post(export_url(name, export)).status_code, 405)
        self.client.force_login(make_admin(email="other@example.com"))
        self.assertEqual(self.client.get(export_url("download", queued)).status_code, 404)
        self.assertFalse(DynamicFormAuditEvent.objects.filter(action=AuditAction.EXPORT_DOWNLOADED).exists())

    def test_retry(self):
        export = self.export("csv")
        self.assertEqual(self.client.get(export_url("retry", export)).status_code, 405)
        refused = self.client.post(export_url("retry", export), follow=True)
        self.assertContains(refused, "Only a failed export can be retried.")
        DynamicFormExport.objects.filter(pk=export.pk).update(status=ExportStatus.FAILED)
        response = self.client.post(export_url("retry", export))
        self.assertRedirects(response, export_url("change", export), fetch_redirect_response=False)
        export.refresh_from_db()
        self.assertEqual(export.status, ExportStatus.QUEUED)

    def test_delete(self):
        export = self.completed()
        page = self.client.get(export_url("delete", export))
        self.assertContains(page, "Delete export")
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(export_url("delete", export))
        self.assertRedirects(response, export_url("changelist"), fetch_redirect_response=False)
        self.assertFalse(DynamicFormExport.objects.exists())
        self.assertFalse(self.storage.exists(export.file.name))
        self.assertTrue(DynamicFormAuditEvent.objects.filter(action=AuditAction.EXPORT_DELETED).exists())
        self.assertEqual(self.client.post(export_url("delete", export)).status_code, 404)
        self.assertEqual(self.client.get("/admin/dynamic_forms/dynamicformexport/not-a-uuid/delete/").status_code, 404)

    def test_request_limit_scopes(self):
        export = self.export("csv")
        expected = [
            (export_url("request"), "GET", "staff-admin"),
            (export_url("request"), "POST", "staff-bulk"),
            (export_url("download", export), "GET", "staff-bulk"),
            (export_url("status", export), "GET", "staff-polling"),
        ]
        for url, method, scope in expected:
            match = resolve(url)
            with self.subTest(url=url, method=method):
                self.assertEqual(classify_route(match.func, match.view_name, method).scope, scope)
