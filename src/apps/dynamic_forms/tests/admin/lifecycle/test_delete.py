"""Deleting a form: manage_access only, never while it has submitted responses, files or CMS placements (Archive
is offered instead); the audit event survives the form."""

from unittest.mock import patch

from django.urls import reverse

from apps.dynamic_forms.constants import AuditAction, ResponseStatus
from apps.dynamic_forms.models import DynamicForm, DynamicFormAuditEvent, DynamicFormResponse
from apps.dynamic_forms.tests.helpers import make_form, make_published_form, place_form

from ..support import AdminCase, admin_user, attach, file_items, form_url, grant, respond


def delete_url(form):
    return reverse("admin:dynamic_forms_dynamicform_delete", args=[form.pk])


class DeleteFormTests(AdminCase):
    def test_an_unused_form_is_deleted_with_its_private_drafts(self):
        form, version = make_published_form(owner=self.owner)
        respond(form, version, {"q_title": "Half done"}, status=ResponseStatus.DRAFT, member=self.owner)
        page = self.client.get(delete_url(form))
        self.assertContains(page, "Delete permanently")
        response = self.client.post(delete_url(form))
        self.assertRedirects(response, "/admin/dynamic_forms/dynamicform/", fetch_redirect_response=False)
        self.assertFalse(DynamicForm.objects.filter(pk=form.pk).exists())
        self.assertFalse(DynamicFormResponse.objects.exists())
        event = DynamicFormAuditEvent.objects.get(action=AuditAction.FORM_DELETED)
        self.assertEqual((event.form_ref, event.form_id), (form.pk, None))

    def test_submitted_responses_block_and_archive_is_offered(self):
        form, version = make_published_form(owner=self.owner)
        respond(form, version, {"q_title": "Kept"})
        page = self.client.get(delete_url(form))
        self.assertContains(page, "It has 1 submitted response.")
        self.assertContains(page, form_url("archive", form))
        self.assertNotContains(page, "Delete permanently")
        self.assertEqual(self.client.post(delete_url(form)).status_code, 409)
        self.assertTrue(DynamicForm.objects.filter(pk=form.pk).exists())

    def test_uploads_and_placements_block(self):
        form, version = make_published_form(owner=self.owner, items=file_items())
        draft = respond(form, version, {}, status=ResponseStatus.DRAFT, member=self.owner)
        attach(draft)
        place_form(form)
        page = self.client.get(delete_url(form))
        self.assertContains(page, "It has 1 uploaded file.")
        self.assertContains(page, "CMS pages place it")
        self.assertEqual(self.client.post(delete_url(form)).status_code, 409)

    def test_a_response_arriving_after_the_page_opened_stops_the_deletion(self):
        form = make_form(owner=self.owner)
        late = ["It has 1 submitted response."]
        with patch("apps.dynamic_forms.admin.form_views.delete.blockers", side_effect=[[], late, late]):
            response = self.client.post(delete_url(form))
        self.assertContains(response, "It has 1 submitted response.", status_code=409)
        self.assertTrue(DynamicForm.objects.filter(pk=form.pk).exists())
        self.assertFalse(DynamicFormAuditEvent.objects.filter(action=AuditAction.FORM_DELETED).exists())

    def test_manage_access_is_required(self):
        form = make_form(owner=self.owner)
        self.login(grant(form, admin_user("Pia"), "edit", "publish"))
        self.assertEqual(self.client.get(delete_url(form)).status_code, 403)
        self.assertEqual(self.client.post(delete_url(form)).status_code, 403)
        self.assertTrue(DynamicForm.objects.filter(pk=form.pk).exists())
