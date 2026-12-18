"""Writes that change a widget's sort orders, pre-id block writers, and id-less payloads keep widgets correct (s12-05)."""

import json

from django.core.cache import cache
from django.test import RequestFactory, TestCase
from rest_framework.test import APIClient

from apps.cms.admin.cms.page_admin.editor import build_editor_context, save_blocks_from_json
from apps.cms.models import CMSBlock, CMSEmbedWidget, CMSPage
from apps.event.tests.helpers import make_admin
from apps.system_intelligence.models import ChatConversation, SystemIntelligenceActionRequest
from apps.system_intelligence.services import actions


class _Messages:
    def __init__(self):
        self.warnings, self.errors = [], []

    def warning(self, request, text):
        self.warnings.append(text)

    def error(self, request, text):
        self.errors.append(text)


def _make_page(slug, bodies):
    page = CMSPage.objects.create(slug=slug, route=f"/{slug}", title=slug.title(), status="published")
    for index, body in enumerate(bodies):
        CMSBlock.objects.create(page=page, block_type="rich_text", sort_order=index, data={"body_html": body})
    return page


class WidgetRefWriteTests(TestCase):
    def setUp(self):
        cache.clear()
        self.actor = make_admin(email="widget-refs@example.com")
        self.page = _make_page("partners", ["A", "B", "C"])
        self.widget = CMSEmbedWidget(widget_type="blocks", page=self.page, slug="sponsors", block_sort_orders=[0])
        self.widget.full_clean()
        self.widget.save()

    def _embedded(self):
        cache.clear()
        return [block["data"]["body_html"] for block in APIClient().get("/cms/embed/sponsors/").data["blocks"]]

    def _record_update(self, changes):
        """A database write of only these fields: the assistant proposes it and an Admin approves it."""
        conversation = ChatConversation.objects.create(created_by=self.actor)
        context = actions.set_action_context(str(conversation.pk), str(self.actor.pk))
        try:
            actions.propose_db_update("cms", "CMSEmbedWidget", str(self.widget.pk), changes)
        finally:
            actions.reset_action_context(context)
        proposal = SystemIntelligenceActionRequest.objects.get(conversation=conversation)
        actions.approve_action_request(proposal.pk, self.actor)

    def _editor_save(self, blocks):
        messages = _Messages()
        request = RequestFactory().post("/admin/", {"blocks_json": json.dumps(blocks)})
        save_blocks_from_json(request, self.page, messages)
        self.assertEqual(messages.errors, [])
        return messages

    def _old_code_page_save(self, bodies):
        """What pre-id code does during a rolling deploy: re-create the page's blocks with fresh ids."""
        CMSBlock.objects.filter(page=self.page).delete()
        for index, body in enumerate(bodies):
            CMSBlock.objects.create(page=self.page, block_type="rich_text", sort_order=index, data={"body_html": body})

    def test_a_sort_order_only_record_write_changes_the_widget(self):
        self._record_update({"block_sort_orders": [2]})

        self.widget.refresh_from_db()
        self.assertEqual(self.widget.block_sort_orders, [2])
        self.assertEqual(self.widget.block_ids, [str(CMSBlock.objects.get(page=self.page, sort_order=2).pk)])
        self.assertEqual(self._embedded(), ["C"])

    def test_a_record_write_of_another_field_keeps_the_ids(self):
        self._editor_save([{"block_type": "rich_text", "data": {"body_html": "New"}}, *self._editor_blocks()])

        self._record_update({"admin_label": "Sponsors"})

        self.assertEqual(self._embedded(), ["A"])

    def test_a_record_write_moving_the_widget_to_another_page_uses_the_sort_orders(self):
        other = _make_page("other", ["X", "Y"])

        self._record_update({"page_id": str(other.pk), "block_sort_orders": [1]})

        self.widget.refresh_from_db()
        self.assertEqual(self.widget.block_ids, [str(CMSBlock.objects.get(page=other, sort_order=1).pk)])

    def test_a_page_save_keeps_the_sort_order_mirror_current(self):
        self._editor_save([{"block_type": "rich_text", "data": {"body_html": "New"}}, *self._editor_blocks()])

        self.widget.refresh_from_db()
        self.assertEqual(self.widget.block_sort_orders, [1])

    def test_removing_the_referenced_block_serves_nothing(self):
        _a, b, c = self._editor_blocks()

        self._editor_save([b, c])

        self.assertEqual(self._embedded(), [])

    def test_a_pre_id_page_save_falls_back_to_sort_orders_and_the_next_save_pins_the_widget(self):
        self._old_code_page_save(["A", "B", "C"])
        self.assertEqual(self._embedded(), ["A"])

        self._editor_save([{"block_type": "rich_text", "data": {"body_html": "New"}}, *self._editor_blocks()])

        self.assertEqual(self._embedded(), ["A"])
        self.widget.refresh_from_db()
        self.assertEqual(self.widget.block_sort_orders, [1])

    def test_an_id_less_save_keeps_the_ids_of_unchanged_blocks(self):
        blocks = [{key: value for key, value in block.items() if key != "id"} for block in self._editor_blocks()]

        messages = self._editor_save([blocks[1], blocks[0], blocks[2]])

        self.assertEqual(messages.warnings, [])
        self.assertEqual(self._embedded(), ["A"])

    def _editor_blocks(self):
        return json.loads(build_editor_context(self.page)["initial_blocks_json"])
