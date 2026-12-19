"""Files replaced in a respondent edit stay attached to the response (old revisions reference them) but are not
listed, counted, filtered on or downloadable: only files of the current answers snapshot are (DESIGN 12)."""

from django.contrib import admin

from apps.dynamic_forms.admin.attachments import download_url
from apps.dynamic_forms.constants import AuditAction, UploadStatus
from apps.dynamic_forms.models import DynamicFormAuditEvent, DynamicFormResponse
from apps.dynamic_forms.services.uploads import can_download
from apps.dynamic_forms.tests.helpers import make_published_form

from ..support import AdminCase, attach, file_items, respond, response_url

LIST = "/admin/dynamic_forms/dynamicformresponse/"


def drop_from_snapshot(response, upload):
    """What a respondent edit that replaces ``upload`` leaves behind: the upload is still attached to the response,
    but the current answers no longer reference it."""
    upload_id = str(upload.pk)
    for entry in response.answers.get("items", []):
        if entry.get("type") == "file_upload":
            entry["files"] = [meta for meta in entry.get("files") or [] if meta.get("upload_id") != upload_id]
            entry["value"] = [value for value in entry.get("value") or [] if value != upload_id] or None
    response.save(update_fields=["answers", "updated_at"])


class ReplacedFileTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = make_published_form(owner=self.owner, items=file_items())
        self.response = respond(self.form, self.version, {"q_title": "One"})
        self.old = attach(self.response, name="old-budget.pdf")
        self.current = attach(self.response, name="new-budget.pdf")
        drop_from_snapshot(self.response, self.old)
        self.only_replaced = respond(self.form, self.version, {"q_title": "Two"})
        drop_from_snapshot(self.only_replaced, attach(self.only_replaced, name="gone.pdf"))

    def listed(self, query=""):
        page = self.client.get(f"{LIST}{query}")
        self.assertEqual(page.status_code, 200)
        return {obj.pk for obj in page.context["cl"].result_list}

    def test_the_replaced_upload_is_still_attached_to_the_response(self):
        self.old.refresh_from_db()
        self.assertEqual((self.old.status, self.old.response_id), (UploadStatus.ATTACHED, self.response.pk))

    def test_download_view_rejects_a_replaced_upload_even_with_a_signed_link(self):
        self.assertFalse(can_download(self.old, user=self.owner))
        self.assertEqual(self.client.get(download_url(self.old, self.owner)).status_code, 403)
        self.assertFalse(DynamicFormAuditEvent.objects.filter(action=AuditAction.ATTACHMENT_DOWNLOADED).exists())
        self.assertEqual(self.client.get(download_url(self.current, self.owner)).status_code, 200)

    def test_detail_page_lists_and_links_only_current_files(self):
        page = self.client.get(response_url("change", self.response.pk))
        self.assertEqual(page.status_code, 200)
        names = [file["name"] for row in page.context["answer_rows"] for file in row["files"]]
        self.assertEqual(names, ["new-budget.pdf"])
        self.assertNotContains(page, "old-budget.pdf")
        self.assertNotContains(page, str(self.old.pk))

    def test_files_column_counts_only_current_files(self):
        model_admin = admin.site._registry[DynamicFormResponse]
        self.response.refresh_from_db()
        self.only_replaced.refresh_from_db()
        self.assertEqual(model_admin.attachments_column(self.response), 1)
        self.assertEqual(model_admin.attachments_column(self.only_replaced), 0)

    def test_attachments_filter_uses_current_files(self):
        self.assertEqual(self.listed("?attachments=yes"), {self.response.pk})
        self.assertEqual(self.listed("?attachments=no"), {self.only_replaced.pk})
