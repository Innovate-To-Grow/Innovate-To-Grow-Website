"""Deleting responses: delete_responses only, an explicit typed confirmation with counts, files removed from
storage, one audit event per response."""

from unittest.mock import patch

from django.contrib import admin
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.test import RequestFactory

from apps.dynamic_forms.constants import AuditAction
from apps.dynamic_forms.models import DynamicFormResponse, DynamicFormUpload
from apps.dynamic_forms.tests.helpers import make_published_form

from ..support import AdminCase, admin_user, attach, file_items, grant, respond, response_url

LIST = "/admin/dynamic_forms/dynamicformresponse/"


class DeleteResponsesTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.form, version = make_published_form(owner=self.owner, items=file_items())
        self.first = respond(self.form, version, {"q_title": "One"})
        self.second = respond(self.form, version, {"q_title": "Two"})
        self.upload = attach(self.first)
        self.file_name = self.upload.file.name

    def act(self, responses, **extra):
        data = {"action": "delete_selected_responses", ACTION_CHECKBOX_NAME: [str(r.pk) for r in responses], **extra}
        return self.client.post(LIST, data)

    def test_confirmation_page_then_deletion(self):
        page = self.act([self.first, self.second], index="0")
        self.assertEqual(page.status_code, 200)
        self.assertEqual((page.context["counts"]["responses"], page.context["counts"]["files"]), (2, 1))
        self.assertEqual(DynamicFormResponse.objects.count(), 2)
        wrong = self.act([self.first, self.second], confirm_delete="delete")
        self.assertTrue(wrong.context["wrong_word"])
        self.assertEqual(DynamicFormResponse.objects.count(), 2)
        with self.captureOnCommitCallbacks(execute=True):
            done = self.act([self.first, self.second], confirm_delete="DELETE")
        self.assertEqual(done.status_code, 302)
        self.assertFalse(DynamicFormResponse.objects.exists())
        self.assertFalse(DynamicFormUpload.objects.exists())
        self.assertFalse(self.storage.exists(self.file_name))
        self.assertEqual(self.audit_actions(self.form).count(AuditAction.RESPONSE_DELETED), 2)

    def test_select_across_deletes_every_listed_response(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.act([self.first], confirm_delete="DELETE", select_across="1")
        self.assertFalse(DynamicFormResponse.objects.exists())

    def test_the_confirmation_posts_back_exactly_what_it_counted(self):
        attach(self.first, name="second.pdf")
        page = self.act([self.first], index="0", select_across="1")
        self.assertEqual(page.context["counts"]["forms"], [(self.form.title, 2)])
        self.assertEqual(set(page.context["selection"]), {str(self.first.pk), str(self.second.pk)})
        self.assertContains(page, 'name="select_across" value="0"')
        late = respond(self.form, self.first.version, {"q_title": "Late"})
        with self.captureOnCommitCallbacks(execute=True):
            self.act([self.first, self.second], confirm_delete="DELETE", select_across="0")
        self.assertEqual(list(DynamicFormResponse.objects.values_list("pk", flat=True)), [late.pk])

    def test_too_many_at_once_is_refused(self):
        with patch("apps.dynamic_forms.admin.responses.deletion.MAX_DELETE", 1):
            response = self.act([self.first, self.second], index="0")
        self.assertEqual(response.status_code, 302)
        self.assertIn("Delete at most", " ".join(self.messages_of(response)))
        self.assertEqual(DynamicFormResponse.objects.count(), 2)

    def test_delete_responses_capability_is_required(self):
        self.login(grant(self.form, admin_user("Dan"), "view_responses", "review_responses"))
        self.act([self.first], confirm_delete="DELETE")
        self.assertEqual(DynamicFormResponse.objects.count(), 2)
        self.assertEqual(self.client.post(response_url("delete", self.first.pk), {"post": "yes"}).status_code, 403)

    def test_single_delete_page_is_audited_and_removes_files(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(response_url("delete", self.first.pk), {"post": "yes"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(DynamicFormResponse.objects.filter(pk=self.first.pk).exists())
        self.assertFalse(self.storage.exists(self.file_name))
        self.assertEqual(self.audit_actions(self.form).count(AuditAction.RESPONSE_DELETED), 1)

    def test_rows_of_forms_without_the_capability_are_never_deleted(self):
        deleter = admin_user("Dee")
        grant(self.form, deleter, "view_responses")
        other, version = make_published_form(owner=self.owner)
        grant(other, deleter, "view_responses", "delete_responses")
        respond(other, version, {"q_title": "Elsewhere"})
        self.login(deleter)
        response = self.act([self.first], confirm_delete="DELETE")
        self.assertIn("Nothing to delete.", " ".join(self.messages_of(response)))
        self.assertEqual(DynamicFormResponse.objects.filter(form=self.form).count(), 2)

    def test_queryset_deletion_is_audited_too(self):
        model_admin = admin.site._registry[DynamicFormResponse]
        request = RequestFactory().post("/")
        request.user = self.owner
        model_admin.delete_queryset(request, DynamicFormResponse.objects.filter(pk=self.second.pk))
        model_admin.delete_queryset(request, DynamicFormResponse.objects.none())
        self.assertEqual(self.audit_actions(self.form).count(AuditAction.RESPONSE_DELETED), 1)
