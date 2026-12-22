"""The CMS JSON import keeps the ids of a page's blocks, so embed widgets survive a re-import (s12-05)."""

from django.core.cache import cache
from django.test import TestCase

from apps.cms.admin.cms.page_admin.import_export import process_page_data
from apps.cms.admin.cms.page_admin.import_export.export import serialize_page
from apps.cms.models import CMSBlock, CMSEmbedWidget, CMSPage


class ImportBlockIdTests(TestCase):
    def setUp(self):
        cache.clear()
        self.page = CMSPage.objects.create(slug="partners", route="/partners", title="Partners", status="published")
        for index, body in enumerate(["Intro", "Sponsors", "Contact"]):
            CMSBlock.objects.create(page=self.page, block_type="rich_text", sort_order=index, data={"body_html": body})
        self.widget = CMSEmbedWidget(widget_type="blocks", page=self.page, slug="sponsors", block_sort_orders=[1])
        self.widget.full_clean()
        self.widget.save()
        self.sponsors_id = self.widget.block_ids[0]

    def _import(self, page_data):
        (result,) = process_page_data([page_data], action="execute", default_status="draft", validate_required=True)
        self.assertEqual(result["errors"], [])
        return result

    def test_reimporting_an_export_with_a_block_inserted_keeps_the_ids(self):
        exported = serialize_page(self.page)
        exported["blocks"].insert(0, {"block_type": "rich_text", "sort_order": 0, "data": {"body_html": "New"}})
        for index, block in enumerate(exported["blocks"]):
            block["sort_order"] = index

        result = self._import(exported)

        self.assertEqual(result["warnings"], [])
        sponsors = CMSBlock.objects.get(pk=self.sponsors_id)
        self.assertEqual((sponsors.sort_order, sponsors.data["body_html"]), (2, "Sponsors"))

    def test_an_import_that_drops_the_referenced_block_warns(self):
        exported = serialize_page(self.page)
        del exported["blocks"][1]

        result = self._import(exported)

        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn('"sponsors"', result["warnings"][0])
        self.assertFalse(CMSBlock.objects.filter(pk=self.sponsors_id).exists())
