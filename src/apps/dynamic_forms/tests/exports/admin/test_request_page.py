"""The export request page: format choice, frozen selection from the responses list, errors."""

import json
from unittest.mock import patch

from django.contrib.admin import site
from django.core.exceptions import PermissionDenied
from django.test import RequestFactory, override_settings

from apps.dynamic_forms.access import set_grant
from apps.dynamic_forms.admin.exports.request_view import request_view
from apps.dynamic_forms.constants import AuditAction
from apps.dynamic_forms.models import DynamicFormAuditEvent, DynamicFormExport
from apps.dynamic_forms.tests.helpers import make_admin, make_form, make_member

from .cases import ExportAdminCase, export_url

INLINE = "The export is being built now"


class RequestPageTests(ExportAdminCase):
    def test_get_with_a_form_shows_every_format_and_the_count(self):
        response = self.client.get(export_url("request"), {"form": self.form.pk})

        self.assertContains(response, "All 2 submitted responses at this moment.")
        for value in ("csv", "xlsx", "attachments_zip", "complete_zip"):
            self.assertContains(response, f'value="{value}"')
        self.assertContains(response, f"form__id__exact={self.form.pk}")

    def test_get_without_a_form_offers_the_exportable_forms(self):
        make_form(owner=make_admin(email="else@example.com"), title="Not mine")

        response = self.client.get(export_url("request"))

        self.assertContains(response, "Project Proposal")
        self.assertNotContains(response, "Not mine")
        self.assertContains(response, "All submitted responses of the form you choose.")

    def test_post_with_a_format_requests_and_opens_the_export(self):
        with self.captureOnCommitCallbacks(execute=False):
            response = self.client.post(export_url("request"), {"form": self.form.pk, "format": "xlsx", "scope": "all"})

        export = DynamicFormExport.objects.get()
        self.assertRedirects(response, export_url("change", export), fetch_redirect_response=False)
        self.assertEqual((export.format, export.total, export.requested_by), ("xlsx", 2, self.owner))
        self.assertTrue(any(INLINE in text for text in self.messages_of(response)))
        self.assertTrue(DynamicFormAuditEvent.objects.filter(action=AuditAction.EXPORT_REQUESTED).exists())

    @override_settings(BACKGROUND_JOBS_ENABLED=True)
    def test_the_queued_message_when_the_worker_runs(self):
        response = self.client.post(export_url("request"), {"form": self.form.pk, "format": "csv"}, follow=True)
        self.assertContains(response, "The export was queued.")
        self.assertContains(response, "data-export-status-url")

    def test_the_bulk_action_post_without_format_shows_the_choice_and_keeps_the_ids(self):
        ids = [str(self.second.pk)]
        summary = json.dumps({"reviewed": "No"})
        data = {"form": self.form.pk, "scope": "filtered", "response_ids": ids, "filter_summary": summary}

        page = self.client.post(export_url("request"), data)

        self.assertContains(page, "The 1 filtered response (only submitted ones are exported).")
        self.assertContains(page, f'value="{self.second.pk}"')
        created = self.client.post(export_url("request"), {**data, "format": "csv"})
        export = DynamicFormExport.objects.get()
        self.assertEqual(created.status_code, 302)
        self.assertEqual(
            (export.scope, export.response_ids, export.filter_summary), ("filtered", ids, {"reviewed": "No"})
        )

    def test_selected_ids_from_action_checkboxes_and_comma_lists(self):
        data = {
            "form": self.form.pk,
            "scope": "selected",
            "format": "csv",
            "_selected_action": [str(self.first.pk)],
            "response_ids": f"{self.second.pk}, {self.first.pk}",
        }
        self.client.post(export_url("request"), data)
        self.assertEqual(DynamicFormExport.objects.get().total, 2)

    def test_refusals_are_shown_on_the_page(self):
        reader = make_admin(email="reader@example.com")
        set_grant(self.form, reader, ["view_responses", "export_responses"], granted_by=self.owner)
        self.client.force_login(reader)

        page = self.client.post(export_url("request"), {"form": self.form.pk, "format": "complete_zip"})

        self.assertEqual(page.status_code, 400)
        self.assertContains(page, "Download attachments", status_code=400)
        self.assertFalse(DynamicFormExport.objects.exists())
        empty = self.client.post(export_url("request"), {"form": self.form.pk, "format": "csv", "scope": "selected"})
        self.assertContains(empty, "Select at least one response", status_code=400)
        invalid = self.client.post(export_url("request"), {"form": self.form.pk, "format": "pdf"})
        self.assertEqual(invalid.status_code, 400)

    def test_a_selection_over_the_limit_is_refused_not_cut_short(self):
        ids = [str(self.first.pk), str(self.second.pk)]
        data = {"form": self.form.pk, "scope": "filtered", "response_ids": ids}
        with (
            patch("apps.dynamic_forms.admin.exports.forms.MAX_RESPONSE_IDS", 1),
            patch("apps.dynamic_forms.admin.exports.request_view.MAX_RESPONSE_IDS", 1),
        ):
            choice = self.client.post(export_url("request"), data)
            refused = self.client.post(export_url("request"), {**data, "format": "csv"})

        self.assertContains(choice, "one export holds at most that many")
        self.assertNotContains(choice, f'name="response_ids" value="{self.first.pk}"')
        self.assertContains(refused, "one export holds at most that many", status_code=400)
        self.assertFalse(DynamicFormExport.objects.exists())

    def test_hidden_field_problems_are_shown_or_ignored(self):
        # An unknown scope is refused visibly (never widened to "all"), although the field itself is hidden.
        bad_scope = self.client.post(export_url("request"), {"form": self.form.pk, "format": "csv", "scope": "bogus"})
        self.assertContains(bad_scope, "Select a valid choice", status_code=400)
        long_summary = json.dumps({"reviewed": "x" * 6000})
        data = {"form": self.form.pk, "format": "csv", "scope": "selected", "filter_summary": long_summary}
        created = self.client.post(export_url("request"), {**data, "response_ids": [str(self.first.pk)]})
        self.assertEqual(created.status_code, 302)
        self.assertEqual(DynamicFormExport.objects.get(scope="selected").filter_summary, {})

    def test_forms_and_methods_that_are_not_allowed(self):
        self.assertEqual(self.client.get(export_url("request"), {"form": "nope"}).status_code, 404)
        self.assertEqual(self.client.get(export_url("request"), {"form": str(self.version.pk)}).status_code, 404)
        foreign = make_form(owner=make_admin(email="else@example.com"), title="Not mine")
        self.assertEqual(self.client.get(export_url("request"), {"form": foreign.pk}).status_code, 403)
        self.assertEqual(self.client.put(export_url("request")).status_code, 405)
        exporter = make_admin(email="exporter@example.com")
        set_grant(self.form, exporter, ["export_responses", "download_files"], granted_by=self.owner)
        self.client.force_login(exporter)  # export_responses without view_responses
        self.assertEqual(self.client.get(export_url("request"), {"form": self.form.pk}).status_code, 403)
        refused = self.client.post(export_url("request"), {"form": self.form.pk, "format": "csv"})
        self.assertIn(refused.status_code, (400, 403))
        self.assertNotContains(self.client.get(export_url("request")), "Project Proposal")
        self.assertFalse(DynamicFormExport.objects.exists())
        member = make_member(email="member@example.com")
        self.client.force_login(member)
        self.assertEqual(self.client.get(export_url("request")).status_code, 302)
        request = RequestFactory().get(export_url("request"))
        request.user = member
        with self.assertRaises(PermissionDenied):
            request_view(site._registry[DynamicFormExport], request)
