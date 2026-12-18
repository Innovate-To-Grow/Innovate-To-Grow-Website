"""The page editor hands the pickers of extension block types (dynamic_form) their context."""

import json
import re

from django.core.cache import cache
from django.test import RequestFactory, TestCase
from django.urls import reverse

from apps.cms.admin.cms.page_admin.editor import build_editor_context
from apps.cms.models import CMSPage
from apps.cms.models.content.cms.block_types.extensions import BlockExtension
from apps.event.tests.helpers import make_admin

from .fakes import FakeDynamicFormExtension, picker_context, registered_extensions


class BlockExtensionEditorContextTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_context_carries_each_extensions_editor_context_for_the_request(self):
        fake = FakeDynamicFormExtension(slugs={"apply"})
        request = RequestFactory().get("/admin/cms/cmspage/add/")

        with registered_extensions(fake.extension):
            context = build_editor_context(request=request)

        self.assertEqual(json.loads(context["block_extensions_json"]), {"dynamic_form": picker_context(["apply"])})
        self.assertEqual(fake.context_requests, [request])

    def test_context_is_empty_without_extensions(self):
        with registered_extensions():
            context = build_editor_context()

        self.assertEqual(json.loads(context["block_extensions_json"]), {})

    def test_context_json_is_safe_inside_a_script_element(self):
        extension = BlockExtension(
            block_type="dynamic_form",
            validate=lambda data: None,
            editor_context=lambda request: {"forms": [{"slug": "x", "title": "</script><script>alert(1)"}]},
        )
        with registered_extensions(extension):
            raw = build_editor_context()["block_extensions_json"]

        self.assertNotIn("</script>", raw)
        self.assertEqual(json.loads(raw)["dynamic_form"]["forms"][0]["title"], "</script><script>alert(1)")


class BlockExtensionChangeFormTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client.force_login(make_admin(email="block-extensions-admin@example.com"))
        self.page = CMSPage.objects.create(slug="forms-host", route="/forms-host", title="Forms Host", status="draft")

    def test_change_form_exposes_the_extensions_and_loads_the_picker_before_the_editor(self):
        with registered_extensions(FakeDynamicFormExtension(slugs={"apply"}).extension):
            response = self.client.get(reverse("admin:cms_cmspage_change", args=[self.page.pk]))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        match = re.search(r"window\.CMS_BLOCK_EXTENSIONS = (.*?);\n", content)
        self.assertIsNotNone(match)
        self.assertEqual(json.loads(match.group(1)), {"dynamic_form": picker_context(["apply"])})
        picker = content.index("cms/js/block-pickers/dynamic-form-picker.js")
        self.assertLess(content.index("block-editor/primitives.js"), picker)
        self.assertLess(picker, content.index("block-editor/renderers.js"))
        self.assertLess(picker, content.index("block-editor/cms-block-editor.js"))

    def test_add_form_renders_when_no_extension_is_registered(self):
        with registered_extensions():
            response = self.client.get(reverse("admin:cms_cmspage_add"))

        self.assertEqual(response.status_code, 200)
        self.assertIn("window.CMS_BLOCK_EXTENSIONS = {};", response.content.decode())

    def test_a_failing_extension_context_does_not_break_the_editor(self):
        def broken(request):
            raise RuntimeError("database unavailable")

        extension = BlockExtension(block_type="dynamic_form", validate=lambda data: None, editor_context=broken)
        with registered_extensions(extension), self.assertLogs(level="ERROR"):
            response = self.client.get(reverse("admin:cms_cmspage_change", args=[self.page.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertIn("window.CMS_BLOCK_EXTENSIONS = {};", response.content.decode())
