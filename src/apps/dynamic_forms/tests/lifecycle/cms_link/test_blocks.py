"""The dynamic_form block extension: registration, reference validation and the page editor's picker context."""

from types import SimpleNamespace

from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.cms.models import CMSBlock
from apps.cms.models.content.cms.block_types import validate_block_data
from apps.cms.models.content.cms.block_types.extensions import get_block_extension
from apps.dynamic_forms.access import set_grant
from apps.dynamic_forms.models import DynamicFormResponse
from apps.dynamic_forms.services.cms_link.blocks import (
    editor_context,
    register_block_extension,
    validate_block,
)
from apps.dynamic_forms.services.lifecycle import archive
from apps.dynamic_forms.tests.helpers import make_admin, make_form, make_member, make_page, make_published_form


class BlockValidationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.form = make_form(slug="proposal")

    def test_the_extension_is_registered_at_startup(self):
        extension = get_block_extension("dynamic_form")
        self.assertIs(extension.validate, validate_block)
        self.assertIsNone(extension.normalize)
        register_block_extension()
        self.assertEqual(get_block_extension("dynamic_form"), extension)

    def test_an_existing_form_in_any_state_is_valid(self):
        validate_block({"form_slug": " Proposal "})
        archive(self.form, None)
        validate_block_data("dynamic_form", {"form_slug": "proposal"})

    def test_a_missing_reference_is_actionable(self):
        with self.assertRaises(ValidationError) as caught:
            validate_block({"form_slug": "nope"})
        self.assertIn("No dynamic form found with slug 'nope'", caught.exception.messages[0])
        self.assertIn("import it before importing this page", caught.exception.messages[0])
        for data in ({}, {"form_slug": 3}, None):
            with self.subTest(data=data), self.assertRaises(ValidationError):
                validate_block(data)

    def test_cms_block_clean_goes_through_the_extension(self):
        block = CMSBlock(page=make_page(), block_type="dynamic_form", sort_order=0, data={"form_slug": "missing"})
        with self.assertRaises(ValidationError):
            block.full_clean()
        block.data = {"form_slug": "PROPOSAL", "preview_definition": {"x": 1}}
        block.full_clean()
        self.assertEqual(block.data["form_slug"], "proposal")
        self.assertNotIn("preview_definition", block.data)


class EditorContextTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_admin()
        self.viewer = make_admin(email="viewer@example.com")
        self.open_form, self.version = make_published_form(slug="open-form", title="B form", owner=self.owner)
        self.draft = make_form(slug="draft-form", title="A form", owner=self.owner)

    def context(self, user):
        return editor_context(SimpleNamespace(user=user))

    def test_the_picker_lists_every_form_with_links(self):
        context = self.context(self.owner)
        self.assertEqual(context["add_url"], "/admin/dynamic_forms/dynamicform/add/")
        self.assertEqual(context["options_url"], "/admin/dynamic_forms/dynamicform/picker-options/")
        self.assertEqual([form["slug"] for form in context["forms"]], ["draft-form", "open-form"])
        draft, opened = context["forms"]
        self.assertEqual((draft["status"], draft["status_label"]), ("draft", "Draft"))
        self.assertEqual((opened["status"], opened["status_label"]), ("open", "Open"))
        self.assertEqual(opened["change_url"], f"/admin/dynamic_forms/dynamicform/{self.open_form.pk}/change/")
        self.assertEqual(
            opened["responses_url"],
            f"/admin/dynamic_forms/dynamicformresponse/?form__id__exact={self.open_form.pk}",
        )
        self.assertEqual(opened["preview_url"], "/admin/dynamic_forms/dynamicform/preview-definition/?slug=open-form")
        self.assertEqual(
            set(opened), {"slug", "title", "status", "status_label", "change_url", "responses_url", "preview_url"}
        )

    def test_responses_links_need_the_view_responses_capability(self):
        forms = self.context(self.viewer)["forms"]
        self.assertEqual([form["responses_url"] for form in forms], [None, None])
        set_grant(self.open_form, self.viewer, ["view_responses"], granted_by=self.owner)
        forms = {form["slug"]: form for form in self.context(self.viewer)["forms"]}
        self.assertIsNotNone(forms["open-form"]["responses_url"])
        self.assertIsNone(forms["draft-form"]["responses_url"])

    def test_capacity_counts_come_from_submitted_responses(self):
        self.open_form.max_responses = 1
        self.open_form.save()
        DynamicFormResponse.objects.create(form=self.open_form, version=self.version, status="draft")
        self.assertEqual(self.context(self.owner)["forms"][1]["status"], "open")
        DynamicFormResponse.objects.create(form=self.open_form, version=self.version, status="submitted", number=1)
        self.assertEqual(self.context(self.owner)["forms"][1]["status"], "closed")

    def test_non_admins_get_no_forms_and_a_missing_request_gets_no_links(self):
        self.assertEqual(self.context(make_member(email="m@example.com"))["forms"], [])
        self.assertEqual(self.context(AnonymousUser())["forms"], [])
        forms = editor_context(None)["forms"]
        self.assertEqual(len(forms), 2)
        self.assertTrue(all(form["responses_url"] is None for form in forms))
