"""Embed widgets name blocks by id, and the page editor keeps block ids across saves (s12-05 / s13-04)."""

import json

from django.core.cache import cache
from django.test import RequestFactory, TestCase
from rest_framework.test import APIClient

from apps.cms.admin.cms.embed.widget import CMSEmbedWidgetAdminForm
from apps.cms.admin.cms.page_admin.editor import build_editor_context, save_blocks_from_json
from apps.cms.models import CMSBlock, CMSEmbedWidget, CMSPage


class _Messages:
    def __init__(self):
        self.warnings, self.errors = [], []

    def warning(self, request, text):
        self.warnings.append(text)

    def error(self, request, text):
        self.errors.append(text)


def _rich(heading):
    return {
        "block_type": "rich_text",
        "admin_label": "",
        "data": {"heading": heading, "body_html": f"<p>{heading}</p>"},
    }


class StableBlockIdTests(TestCase):
    def setUp(self):
        cache.clear()
        self.page = CMSPage.objects.create(slug="partners", route="/partners", title="Partners", status="published")
        for index, heading in enumerate(["Intro", "Sponsors 2026", "Contact"]):
            CMSBlock.objects.create(
                page=self.page, block_type="rich_text", sort_order=index, data=_rich(heading)["data"]
            )
        self.widget = CMSEmbedWidget(widget_type="blocks", page=self.page, slug="sponsors", block_sort_orders=[1])
        self.widget.full_clean()
        self.widget.save()

    def _editor_blocks(self):
        return json.loads(build_editor_context(self.page)["initial_blocks_json"])

    def _save(self, blocks):
        messages = _Messages()
        request = RequestFactory().post("/admin/", {"blocks_json": json.dumps(blocks)})
        save_blocks_from_json(request, self.page, messages)
        self.assertEqual(messages.errors, [])
        return messages

    def _embedded(self):
        data = APIClient().get("/cms/embed/sponsors/").data
        return [block["data"]["heading"] for block in data["blocks"]]

    def test_widget_stores_the_block_id(self):
        sponsors = CMSBlock.objects.get(page=self.page, sort_order=1)
        self.assertEqual(self.widget.block_ids, [str(sponsors.pk)])

    def test_inserting_a_block_above_keeps_the_widget_content(self):
        blocks = self._editor_blocks()
        self.assertTrue(all(block.get("id") for block in blocks))
        messages = self._save([_rich("Announcement"), *blocks])
        self.assertEqual(messages.warnings, [])
        self.assertEqual(self._embedded(), ["Sponsors 2026"])

    def test_reordering_and_editing_keeps_the_widget_content(self):
        intro, sponsors, contact = self._editor_blocks()
        sponsors["data"]["heading"] = "Sponsors 2026 (updated)"
        self._save([contact, sponsors, intro])
        self.assertEqual(self._embedded(), ["Sponsors 2026 (updated)"])

    def test_deleting_an_earlier_block_keeps_the_widget_content(self):
        _intro, sponsors, contact = self._editor_blocks()
        self._save([sponsors, contact])
        self.assertEqual(self._embedded(), ["Sponsors 2026"])

    def test_deleting_the_referenced_block_warns_and_the_widget_stops_serving_it(self):
        intro, _sponsors, contact = self._editor_blocks()
        messages = self._save([intro, contact])
        self.assertEqual(len(messages.warnings), 1)
        self.assertIn('"sponsors"', messages.warnings[0])
        self.assertIn("now shows nothing", messages.warnings[0])
        self.assertEqual(self._embedded(), [])

    def test_a_duplicated_id_gets_fresh_ids(self):
        intro, sponsors, contact = self._editor_blocks()
        messages = self._save([intro, sponsors, dict(sponsors), contact])
        self.assertEqual(len(messages.warnings), 1)
        self.assertNotIn(sponsors["id"], {str(pk) for pk in CMSBlock.objects.values_list("pk", flat=True)})

    def test_an_id_of_another_page_is_not_taken_over(self):
        other = CMSPage.objects.create(slug="other", route="/other", title="Other", status="published")
        foreign = CMSBlock.objects.create(page=other, block_type="rich_text", sort_order=0, data=_rich("Other")["data"])
        self._save([*self._editor_blocks(), {**_rich("Copied"), "id": str(foreign.pk)}])
        self.assertEqual(CMSBlock.objects.get(pk=foreign.pk).page, other)
        self.assertEqual(CMSBlock.objects.filter(page=self.page).count(), 4)

    def test_widget_without_ids_falls_back_to_sort_orders(self):
        CMSEmbedWidget.objects.filter(pk=self.widget.pk).update(block_ids=[], block_sort_orders=[2])
        self.assertEqual(self._embedded(), ["Contact"])

    def test_admin_form_translates_sort_orders_to_ids(self):
        _intro, sponsors, contact = self._editor_blocks()
        self._save([_rich("Announcement"), sponsors, contact])
        form = CMSEmbedWidgetAdminForm(instance=self.widget)
        self.assertEqual(form.initial["block_sort_orders"], [1])
        data = {
            "widget_type": "blocks",
            "page": str(self.page.pk),
            "slug": "sponsors",
            "admin_label": "",
            "block_sort_orders": json.dumps([1, 2]),
        }
        form = CMSEmbedWidgetAdminForm(data=data, instance=self.widget)
        self.assertTrue(form.is_valid(), form.errors)
        widget = form.save()
        self.assertEqual(widget.block_ids, [sponsors["id"], contact["id"]])
        self.assertEqual(self._embedded(), ["Sponsors 2026", "Contact"])
