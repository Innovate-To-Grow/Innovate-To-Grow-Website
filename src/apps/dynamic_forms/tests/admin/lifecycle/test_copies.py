"""Duplicate, export the design and import it: any Admin, the copy is a new draft owned by whoever made it."""

import json

from django.core.files.uploadedfile import SimpleUploadedFile

from apps.dynamic_forms.access import form_capabilities
from apps.dynamic_forms.constants import CAPABILITIES, AuditAction, LifecycleState
from apps.dynamic_forms.models import DynamicForm
from apps.dynamic_forms.services.lifecycle import export_form
from apps.dynamic_forms.tests.helpers import make_form, make_published_form

from ..support import AdminCase, admin_user, form_url


def design_file(data, name="design.json"):
    return SimpleUploadedFile(name, json.dumps(data).encode(), content_type="application/json")


class DuplicateTests(AdminCase):
    def test_any_admin_duplicates_and_owns_the_copy(self):
        form, _version = make_published_form(owner=self.owner)
        copier = self.login(admin_user("Cara"))
        page = self.client.get(form_url("duplicate", form))
        self.assertContains(page, "Duplicate this form")
        self.assertEqual(DynamicForm.objects.count(), 1)
        response = self.client.post(form_url("duplicate", form))
        copy = DynamicForm.objects.exclude(pk=form.pk).get()
        self.assertRedirects(
            response, f"/admin/dynamic_forms/dynamicform/{copy.pk}/change/", fetch_redirect_response=False
        )
        self.assertEqual((copy.lifecycle_state, copy.owner), (LifecycleState.DRAFT, copier))
        self.assertEqual(set(form_capabilities(copier, copy)), set(CAPABILITIES))
        self.assertEqual(copy.draft_schema, form.draft_schema)
        self.assertIn(AuditAction.FORM_DUPLICATED, self.audit_actions(copy))


class ExportDesignTests(AdminCase):
    def test_post_downloads_the_design(self):
        form = make_form(owner=self.owner, slug="judging-rubric")
        self.assertContains(self.client.get(form_url("export_design", form)), "Export the design")
        response = self.client.post(form_url("export_design", form))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json; charset=utf-8")
        self.assertIn('attachment; filename="judging-rubric-design.json"', response["Content-Disposition"])
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        data = json.loads(response.content)
        self.assertEqual(data, json.loads(json.dumps(export_form(form))))
        self.assertNotIn("responses", data)


class ImportTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.source = make_form(owner=self.owner, slug="source-form", title="Source form")
        self.design = json.loads(json.dumps(export_form(self.source)))

    def test_import_creates_a_new_draft(self):
        importer = self.login(admin_user("Ian"))
        self.assertContains(self.client.get(form_url("import")), "Import a dynamic form")
        response = self.client.post(form_url("import"), {"file": design_file(self.design), "slug": "imported-form"})
        created = DynamicForm.objects.get(slug="imported-form")
        self.assertRedirects(
            response, f"/admin/dynamic_forms/dynamicform/{created.pk}/change/", fetch_redirect_response=False
        )
        self.assertEqual(created.owner, importer)
        ids = [item["id"] for item in created.draft_schema["items"]]
        self.assertEqual(ids, [item["id"] for item in self.source.draft_schema["items"]])
        self.assertIn(AuditAction.FORM_IMPORTED, self.audit_actions(created))

    def test_taken_slug_is_refused(self):
        response = self.client.post(form_url("import"), {"file": design_file(self.design)})
        self.assertEqual(response.status_code, 400)
        self.assertTrue(response.context["errors"])
        self.assertEqual(DynamicForm.objects.count(), 1)

    def test_unreadable_files_are_refused(self):
        for upload in (
            SimpleUploadedFile("design.json", b"{not json"),
            SimpleUploadedFile("design.json", b"[1, 2]"),
            SimpleUploadedFile("design.json", b"\xff\xfe"),
        ):
            with self.subTest(upload=upload.read()):
                upload.seek(0)
                response = self.client.post(form_url("import"), {"file": upload})
                self.assertContains(response, "The file could not be read.", status_code=400)

    def test_a_foreign_document_is_refused(self):
        response = self.client.post(form_url("import"), {"file": design_file({"format": "other"}), "slug": "x-form"})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(DynamicForm.objects.filter(slug="x-form").exists())
