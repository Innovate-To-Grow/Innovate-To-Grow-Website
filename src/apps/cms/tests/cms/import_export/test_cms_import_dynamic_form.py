"""Page import/export of dynamic_form blocks: only the form reference travels, and it must resolve here."""

import json

from django.core.files.uploadedfile import SimpleUploadedFile

from apps.cms.models import CMSBlock, CMSPage
from apps.cms.tests.admin.block_extensions.fakes import FakeDynamicFormExtension, registered_extensions
from apps.cms.tests.cms.import_export.test_cms_import import _CMSImportCase

DEFAULTS = {"show_title": True, "show_description": True, "width": "standard", "show_progress": True}


def _page(slug, form_slug, **data):
    return {
        "slug": slug,
        "route": f"/{slug}",
        "title": slug.title(),
        "blocks": [{"block_type": "dynamic_form", "sort_order": 0, "data": {"form_slug": form_slug, **data}}],
    }


class DynamicFormBlockImportTests(_CMSImportCase):
    def setUp(self):
        super().setUp()
        self.enterContext(registered_extensions(FakeDynamicFormExtension(slugs={"apply"}).extension))

    def import_pages(self, pages, action="execute"):
        upload = SimpleUploadedFile("import.json", self._make_bundle(pages), content_type="application/json")
        return self.client.post(
            "/admin/cms/cmspage/import/", {"json_file": upload, "action": action}, format="multipart"
        )

    def test_import_stores_the_normalized_reference(self):
        response = self.import_pages([_page("apply", "Apply", show_title=False, preview_definition={"items": []})])

        self.assertEqual(response.status_code, 200)
        block = CMSPage.objects.get(slug="apply").blocks.get()
        self.assertEqual(block.data, {**DEFAULTS, "form_slug": "apply", "show_title": False})

    def test_import_rejects_a_page_whose_form_does_not_exist_here(self):
        response = self.import_pages([_page("intake", "intake-2027"), _page("apply", "apply")])

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn("Block #1 (dynamic_form): No dynamic form found with slug &#x27;intake-2027&#x27;.", content)
        self.assertIn("import it before importing this page.", content)
        self.assertFalse(CMSPage.objects.filter(slug="intake").exists())
        self.assertTrue(CMSPage.objects.filter(slug="apply").exists())

    def test_dry_run_reports_the_missing_form_without_writing(self):
        response = self.import_pages([_page("intake", "intake-2027")], action="dry_run")

        self.assertIn("No dynamic form found with slug", response.content.decode())
        self.assertFalse(CMSPage.objects.filter(slug="intake").exists())

    def test_import_fails_with_a_clear_message_where_dynamic_forms_are_unavailable(self):
        with registered_extensions():
            response = self.import_pages([_page("apply", "apply")])

        self.assertIn("Dynamic forms are not available on this site.", response.content.decode())
        self.assertFalse(CMSPage.objects.filter(slug="apply").exists())

    def test_export_carries_only_the_reference_and_options(self):
        page = CMSPage.objects.create(slug="apply", route="/apply", title="Apply", status="published")
        data = {**DEFAULTS, "form_slug": "apply", "width": "narrow"}
        CMSBlock.objects.create(page=page, block_type="dynamic_form", sort_order=0, data=data)

        response = self.client.get("/admin/cms/cmspage/export/")

        bundle = json.loads(response.content)
        blocks = [block for exported in bundle["pages"] if exported["slug"] == "apply" for block in exported["blocks"]]
        self.assertEqual([(block["block_type"], block["data"]) for block in blocks], [("dynamic_form", data)])
