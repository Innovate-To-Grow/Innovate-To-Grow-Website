from unittest.mock import patch
from urllib.parse import urlsplit

from django.core.files.base import ContentFile
from django.db import transaction
from django.urls import reverse

from apps.dynamic_forms.models import DynamicFormAuditEvent, DynamicFormExport, DynamicFormResponse
from apps.dynamic_forms.services.exports.requests.frozen import freeze_response_ids
from apps.dynamic_forms.tests.admin.support.factories import admin_user, attach, file_items, grant, respond
from apps.dynamic_forms.tests.helpers import make_published_form, use_in_memory_storage

from .. import decide
from ..workflows import EXECUTE, PREVIEW, WorkflowTests, args


class ResponseTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.storage = use_in_memory_storage(self)
        self.form, self.version = make_published_form(owner=self.admin, items=file_items())
        self.response = respond(self.form, self.version, {"q_title": "Wetlands"})
        self.pk = str(self.response.pk)

    def test_review_and_moderation_use_grants_and_audit(self):
        upload = attach(self.response)
        data = self.inspect("forms.answers", pk=self.pk)
        self.assertIn("Wetlands", str(data["answers"]))
        self.assertNotIn("signature=", str(data))
        self.assertNotIn("download_url", str(data))
        self.assertEqual(data["uploads"][0]["file"], "report.pdf")
        self.apply(
            "dynamic_forms.DynamicFormResponse.change",
            pk=self.pk,
            values={"reviewed": True, "internal_notes": "Checked"},
        )
        self.response.refresh_from_db()
        self.assertEqual(self.response.reviewed_by, self.admin)
        self.assertEqual(self.response.internal_notes, "Checked")
        params = {"pk": self.pk, "upload_id": str(upload.pk)}
        self.assertIn("No such", self.refused("forms.moderate", pk=self.pk, upload_id=self.pk, action="release"))
        self.assertTrue(self.apply("forms.moderate", **params, action="quarantine", reason="  wrong  file ")["changed"])
        upload.refresh_from_db()
        self.assertEqual(upload.quarantine_reason, "wrong file")
        self.assertTrue(self.apply("forms.moderate", **params, action="release")["changed"])
        self.assertTrue(DynamicFormAuditEvent.objects.filter(actor=self.admin, action="upload_released").exists())
        self.assertEqual(self.apply("forms.delete_responses", pks=[self.pk])["files"], 1)
        self.assertFalse(DynamicFormResponse.objects.filter(pk=self.pk).exists())
        self.assertTrue(DynamicFormAuditEvent.objects.filter(action="response_deleted").exists())

    def test_unrelated_admin_has_design_but_not_answers(self):
        other, version = make_published_form(owner=admin_user())
        pk = str(respond(other, version).pk)
        self.fails(PREVIEW, args("forms.answers", pk=pk))
        self.refused("forms.delete_responses", pks=[pk])
        self.refused("forms.export", form=str(other.pk), format="csv")
        grant(other, self.admin, "view_responses", "export_responses")
        self.inspect("forms.answers", pk=pk)
        self.refused("dynamic_forms.DynamicFormResponse.change", pk=pk, values={"reviewed": True})
        self.assertIn("Download", self.refused("forms.export", form=str(other.pk), format="complete_zip"))
        mixed = self.refused("forms.export", form=str(other.pk), format="csv", pks=[pk, self.pk])
        self.assertIn("one form", mixed)

    def test_export_authority_is_rechecked_even_after_signoff(self):
        other, version = make_published_form(owner=admin_user())
        pk = str(respond(other, version).pk)
        grant(other, self.admin, "view_responses", "export_responses", "download_files")
        payload = args("forms.export", form=str(other.pk), format="complete_zip", pks=[pk])
        decide(self.ok(EXECUTE, payload), self.admin)
        grant(other, self.admin, "view_responses", "export_responses")
        self.fails(EXECUTE, payload)
        self.assertFalse(DynamicFormExport.objects.exists())

    def test_job_links_an_export_only_for_its_requester(self):
        from django.test import override_settings

        from apps.core.models import BackgroundJob
        from apps.mcp_server.tests.helpers import McpTestClient, make_admin, make_connection, make_token

        with override_settings(BACKGROUND_JOBS_ENABLED=True):
            pk = self.apply("forms.export", form=str(self.form.pk), format="csv")["export_id"]
        job = BackgroundJob.objects.get(kind="dynamic_forms.export_responses")
        params = {"job_id": str(job.pk)}
        data = self.ok("get_background_job_status", params)
        self.assertEqual(data["export_id"], pk)
        self.assertEqual(data["review_operation"], "forms.retry_export")
        other = McpTestClient(make_token(make_connection(make_admin("other@example.com"))))
        info, failed = other.call_json("get_background_job_status", params)
        self.assertFalse(failed, info)
        self.assertNotIn(pk, str(info))
        self.assertNotIn("review_operation", info)

    def test_filtered_export_matches_browser_and_never_keeps_query_text(self):
        other = respond(self.form, self.version)
        DynamicFormResponse.objects.filter(pk=other.pk).update(reviewed=True)
        params = {"form": str(self.form.pk), "format": "csv"}
        choices = {"filters": {"reviewed": False}, "admin_filters": {"status": "submitted"}}
        self.assertIn("either pks", self.refused("forms.export", **params, **choices, pks=[self.pk]))
        with patch("apps.dynamic_forms.admin.exports.forms.MAX_RESPONSE_IDS", 0):
            self.assertIn("Narrow", self.refused("forms.export", **params, **choices))
        self.client.force_login(self.admin)

        def result():
            return DynamicFormExport.objects.values(
                "form_id", "requested_by_id", "format", "response_ids", "scope", "total"
            ).get()

        with transaction.atomic():
            response = self.client.post(
                reverse("admin:dynamic_forms_dynamicformexport_request"),
                {**params, "scope": "filtered", "response_ids": [self.pk]},
            )
            self.assertEqual(response.status_code, 302)
            expected = result()
            transaction.set_rollback(True)
        self.apply("forms.export", **params, **choices)
        self.assertEqual(result(), expected)
        term = f"#{self.response.number}"
        data = self.inspect("forms.export", **params, query=term)
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["filter_summary"]["search"], "applied")
        self.assertNotIn(term, str(data))

    def test_all_export_rechecks_the_exact_selection_at_dispatch(self):
        call = args("forms.export", form=str(self.form.pk), format="csv")
        decide(self.ok(EXECUTE, call), self.admin)

        def changed(form, scope, ids):
            respond(form, self.version)
            return freeze_response_ids(form, scope, ids)

        with patch("apps.dynamic_forms.services.exports.requests.create.freeze_response_ids", side_effect=changed):
            self.assertIn("selection changed", self.fails(EXECUTE, call))
        self.assertFalse(DynamicFormExport.objects.exists())

    def test_export_selection_status_retry_and_removal(self):
        second = respond(self.form, self.version)
        params = {"form": str(self.form.pk), "format": "csv"}
        with patch("apps.dynamic_forms.admin.responses.admin.DynamicFormResponseAdmin.get_actions", return_value={}):
            self.assertIn("unavailable", self.refused("forms.export", pks=[self.pk], **params))
            self.assertIn("cannot delete", self.refused("forms.delete_responses", pks=[self.pk]))
        self.assertEqual(self.inspect("forms.export", **params)["count"], 2)
        pk = self.apply("forms.export", pks=[self.pk], **params)["export_id"]
        status = self.inspect("forms.export_status", pk=pk)
        self.assertEqual(status["total"], 1)
        self.assertEqual(status["id"], pk)
        self.assertEqual(status["processed"], 0)
        self.assertIsNone(status["download_url"])
        export = DynamicFormExport.objects.get(pk=pk)
        self.assertEqual(export.requested_by, self.admin)
        self.assertNotIn(str(second.pk), str(export.response_ids))
        DynamicFormExport.objects.filter(pk=pk).update(status="failed")
        self.assertTrue(self.apply("forms.retry_export", pk=pk)["retried"])
        self.assertTrue(self.apply("forms.delete_export", pk=pk)["deleted"])
        self.assertFalse(DynamicFormExport.objects.exists())

    def test_private_export_delivery_requires_approval_and_reaudits(self):
        name = "forms.download_export"
        pk = self.apply("forms.export", form=str(self.form.pk), format="csv")["export_id"]
        self.assertIn("incomplete", self.refused(name, pk=pk))
        export = DynamicFormExport.objects.get(pk=pk)
        content = b"title\nFixture answer\n"
        export.file.save("export.csv", ContentFile(content), save=False)
        export.status = "completed"
        export.filename = "export.csv"
        export.size = len(content)
        export.save()
        args_for_download = args(name, pk=pk)
        proposal = self.ok(EXECUTE, args_for_download)
        self.assertNotIn("Fixture answer", str(proposal))
        self.assertNotIn("admin_url", proposal)
        result = self.finish(proposal, EXECUTE, args_for_download)
        path = urlsplit(result["admin_url"]).path
        self.client.force_login(admin_user())
        self.assertEqual(self.client.get(path).status_code, 404)
        self.client.force_login(self.admin)
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), content)
        self.assertTrue(DynamicFormAuditEvent.objects.filter(action="export_downloaded", target_ref=pk).exists())
