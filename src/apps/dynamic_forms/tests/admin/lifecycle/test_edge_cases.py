"""Edge cases of the form pages: only GET and POST, oversized or malformed input, closed forms, deleted forms in
the audit log."""

from django.contrib import admin
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.dynamic_forms.admin.form_views.copies import MAX_IMPORT_BYTES
from apps.dynamic_forms.constants import AuditAction
from apps.dynamic_forms.services.lifecycle import close, record
from apps.dynamic_forms.tests.helpers import make_form, make_published_form

from ..support import AdminCase, admin_user, attach, file_items, form_url, respond, response_url


class MethodTests(AdminCase):
    def test_other_methods_are_refused(self):
        form, version = make_published_form(owner=self.owner, items=file_items())
        upload = attach(respond(form, version, {"q_title": "One"}))
        urls = [
            form_url("duplicate", form),
            form_url("export_design", form),
            form_url("access", form),
            form_url("import"),
            form_url("preview_definition"),
            reverse("admin:dynamic_forms_dynamicform_delete", args=[form.pk]),
            response_url("upload_quarantine", upload.pk),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.put(url).status_code, 405)


class InputEdgeTests(AdminCase):
    def test_import_size_limit(self):
        big = SimpleUploadedFile("design.json", b" " * (MAX_IMPORT_BYTES + 1))
        response = self.client.post(form_url("import"), {"file": big})
        self.assertContains(response, "larger than 1 MB", status_code=400)

    def test_publish_with_a_malformed_revision_is_stale(self):
        form = make_form(owner=self.owner)
        response = self.client.post(form_url("publish", form), {"draft_revision": "abc"})
        self.assertContains(response, "The draft changed after this page was opened.", status_code=400)

    def test_closed_form_tools_and_publish_note(self):
        form, _version = make_published_form(owner=self.owner)
        close(form, self.owner)
        page = self.client.get(reverse("admin:dynamic_forms_dynamicform_change", args=[form.pk]))
        self.assertIn("reopen", [tool["name"] for tool in page.context["df_tools"]])
        self.assertContains(self.client.get(form_url("publish", form)), "The form stays closed after publishing")

    def test_a_former_admin_cannot_be_added(self):
        form = make_form(owner=self.owner)
        demoted = admin_user("Dora")
        url = form_url("access", form)
        data = {"members": [str(self.owner.pk)], f"caps_{self.owner.pk}": ["manage_access"]}
        type(demoted).objects.filter(pk=demoted.pk).update(is_staff=False)
        response = self.client.post(url, {**data, "new_member": str(demoted.pk), "caps_new": ["edit"]})
        self.assertContains(response, "Choose an active Admin to add.", status_code=400)


class DeletedFormAuditTests(AdminCase):
    def test_events_of_a_deleted_form_name_it_by_reference(self):
        form = make_form(owner=self.owner)
        event = record(AuditAction.FORM_UPDATED, actor=self.owner, form=form)
        model_admin = admin.site._registry[type(event)]
        type(event).objects.filter(pk=event.pk).update(form=None)
        event.refresh_from_db()
        self.assertEqual(model_admin.form_column(event), f"Deleted form ({str(form.pk)[:8]})")
