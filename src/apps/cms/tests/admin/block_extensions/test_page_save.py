"""Saving a page with dynamic_form blocks: unknown forms refuse the save, known ones are stored normalized."""

from django.test import override_settings

from apps.cms.models import CMSBlock, CMSPage
from apps.cms.services.pages import duplicate_page
from apps.cms.tests.admin.page_save.helpers import PageSaveTestCase, page_form_data

from .fakes import FakeDynamicFormExtension, registered_extensions

DEFAULTS = {"show_title": True, "show_description": True, "width": "standard", "show_progress": True}


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class DynamicFormBlockPageSaveTests(PageSaveTestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(registered_extensions(FakeDynamicFormExtension(slugs={"apply"}).extension))
        self.page = CMSPage.objects.create(slug="apply-page", route="/apply-page", title="Apply", status="draft")

    def post_blocks(self, blocks, **overrides):
        return self.client.post(self.change_url(self.page), page_form_data(self.page, blocks, **overrides))

    def test_known_form_is_saved_with_normalized_data(self):
        block = {
            "block_type": "dynamic_form",
            "sort_order": 0,
            "admin_label": "Application",
            "data": {"form_slug": " APPLY ", "width": "wide", "preview_definition": {"items": [{"id": "q_1"}]}},
        }

        response = self.post_blocks([block])

        self.assertEqual(response.status_code, 302)
        stored = self.page.blocks.get()
        self.assertEqual(stored.block_type, "dynamic_form")
        self.assertEqual(stored.data, {**DEFAULTS, "form_slug": "apply", "width": "wide"})

    def test_unknown_form_refuses_the_save_and_keeps_the_posted_blocks(self):
        CMSBlock.objects.create(page=self.page, block_type="rich_text", sort_order=0, data={"body_html": "<p>Hi</p>"})
        block = {"block_type": "dynamic_form", "sort_order": 1, "admin_label": "", "data": {"form_slug": "nope"}}

        response = self.post_blocks([block], title="Apply (renamed)")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No dynamic form found with slug &#x27;nope&#x27;.")
        self.assertContains(response, "nope")  # the editor re-renders the posted block, not the stored ones
        self.page.refresh_from_db()
        self.assertEqual(self.page.title, "Apply")
        self.assertEqual(list(self.page.blocks.values_list("block_type", flat=True)), ["rich_text"])

    def test_block_without_a_form_refuses_the_save(self):
        block = {"block_type": "dynamic_form", "sort_order": 0, "admin_label": "", "data": {"form_slug": ""}}

        response = self.post_blocks([block])

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "requires a form")
        self.assertFalse(self.page.blocks.exists())

    def test_without_the_extension_the_block_cannot_be_saved(self):
        block = {"block_type": "dynamic_form", "sort_order": 0, "admin_label": "", "data": {"form_slug": "apply"}}

        with registered_extensions():
            response = self.post_blocks([block])

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Dynamic forms are not available on this site.")
        self.assertFalse(self.page.blocks.exists())


class DynamicFormBlockDuplicationTests(PageSaveTestCase):
    def test_duplicating_a_page_keeps_its_form_references_and_options(self):
        page = CMSPage.objects.create(slug="intake", route="/intake", title="Intake", status="published")
        data = {**DEFAULTS, "form_slug": "apply", "show_progress": False}
        CMSBlock.objects.create(page=page, block_type="dynamic_form", sort_order=0, admin_label="Form", data=data)
        CMSBlock.objects.create(page=page, block_type="dynamic_form", sort_order=1, data={**DEFAULTS, "form_slug": "x"})

        # Duplication copies blocks as stored, even when a form is no longer available here.
        with registered_extensions():
            copy = duplicate_page(page)

        copied = list(copy.blocks.order_by("sort_order").values_list("block_type", "admin_label", "data"))
        self.assertEqual(
            copied,
            [("dynamic_form", "Form", data), ("dynamic_form", "", {**DEFAULTS, "form_slug": "x"})],
        )
        self.assertEqual(copy.status, "draft")
        self.assertEqual(page.blocks.count(), 2)
