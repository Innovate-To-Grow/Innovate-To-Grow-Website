"""A page form error brings the editor back with the blocks the admin submitted, not the stored ones."""

import json
import re

from django.test import RequestFactory
from django.urls import reverse

from apps.cms.admin.cms.page_admin.editor import build_editor_context
from apps.cms.models import CMSBlock, CMSPage

from .helpers import PageSaveTestCase, page_form_data

EDITED = [
    {"block_type": "rich_text", "sort_order": 0, "admin_label": "", "data": {"body_html": "<p>EDITED</p>"}},
    {"block_type": "notice", "sort_order": 1, "admin_label": "", "data": {"body_html": "<p>NEW</p>"}},
]


def editor_blocks(response):
    match = re.search(r"window\.CMS_INITIAL_BLOCKS = (.*?);\n", response.content.decode())
    return json.loads(match.group(1))


class FormErrorKeepsPostedBlocksTests(PageSaveTestCase):
    def setUp(self):
        super().setUp()
        self.page = CMSPage.objects.create(slug="about-us", route="/about-us", title="About", status="draft")
        CMSBlock.objects.create(page=self.page, block_type="rich_text", sort_order=0, data={"body_html": "<p>old</p>"})

    def test_change_form_error_reseeds_the_editor_from_the_posted_blocks(self):
        response = self.client.post(self.change_url(self.page), page_form_data(self.page, EDITED, title=""))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This field is required")
        self.assertEqual(editor_blocks(response), EDITED)
        self.assertNotIn("\\u003Cp\\u003Eold", response.content.decode())
        self.assertEqual(list(self.page.blocks.values_list("data", flat=True)), [{"body_html": "<p>old</p>"}])

    def test_add_form_error_keeps_the_drafted_blocks(self):
        data = page_form_data(self.page, EDITED, route="/new-page", title="New page")  # slug "about-us" is taken

        response = self.client.post(reverse("admin:cms_cmspage_add"), data)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(editor_blocks(response), EDITED)
        self.assertFalse(CMSPage.objects.filter(route="/new-page").exists())

    def test_posted_blocks_are_escaped_for_the_inline_script(self):
        blocks = [{"block_type": "rich_text", "data": {"body_html": "</script><script>window.__x=1</script>"}}]

        response = self.client.post(self.change_url(self.page), page_form_data(self.page, blocks, title=""))

        self.assertNotIn("</script><script>window.__x=1", response.content.decode())
        self.assertEqual(editor_blocks(response), blocks)

    def test_get_and_unreadable_posts_start_from_the_stored_blocks(self):
        stored = [{"block_type": "rich_text", "sort_order": 0, "admin_label": "", "data": {"body_html": "<p>old</p>"}}]
        stored[0]["id"] = str(self.page.blocks.get().pk)  # the editor keeps each block's id (s12-05)
        factory = RequestFactory()
        for request in (
            factory.get("/"),
            factory.post("/", {"blocks_json": "{not json"}),
            factory.post("/", {"blocks_json": json.dumps({"not": "a list"})}),
            factory.post("/", {}),
        ):
            with self.subTest(method=request.method, body=request.POST.get("blocks_json")):
                context = build_editor_context(self.page, request)
                self.assertEqual(json.loads(context["initial_blocks_json"]), stored)
        self.assertEqual(build_editor_context(request=factory.post("/", {})).get("initial_blocks_json"), "[]")
