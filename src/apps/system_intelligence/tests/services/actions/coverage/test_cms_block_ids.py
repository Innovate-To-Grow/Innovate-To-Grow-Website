"""Applying an AI CMS page change keeps block ids, and reports the embed widgets a removed block empties (s12-05)."""

import json

from apps.cms.models import CMSBlock, CMSEmbedWidget, CMSPage
from apps.system_intelligence.models import SystemIntelligenceActionRequest
from apps.system_intelligence.services import actions
from apps.system_intelligence.services.actions.cms import actions as cms_actions

from ..support.base import SystemIntelligenceActionBase


def _rich(body):
    return {"block_type": "rich_text", "data": {"body_html": body}}


class CmsBlockIdApplyTests(SystemIntelligenceActionBase):
    def setUp(self):
        super().setUp()
        self.page = CMSPage.objects.create(slug="partners", route="/partners", title="Partners", status="published")
        for index, body in enumerate(["Intro", "Sponsors", "Contact"]):
            CMSBlock.objects.create(page=self.page, block_type="rich_text", sort_order=index, data={"body_html": body})
        widget = CMSEmbedWidget(widget_type="blocks", page=self.page, slug="sponsors", block_sort_orders=[1])
        widget.full_clean()
        widget.save()
        self.sponsors_id = widget.block_ids[0]

    def _detail_blocks(self):
        return json.loads(cms_actions.get_cms_page_detail(page_id=str(self.page.pk)))["blocks"]

    def _approve(self, blocks):
        proposal = cms_actions.propose_cms_page_update(page_id=str(self.page.pk), blocks=blocks)
        action = actions.approve_action_request(proposal["action_request"]["id"], self.admin_user)
        return actions.serialize_action_request(action)

    def test_inserting_a_block_keeps_the_referenced_block(self):
        result = self._approve([_rich("New"), *self._detail_blocks()])

        self.assertEqual(result["warnings"], [])
        sponsors = CMSBlock.objects.get(pk=self.sponsors_id)
        self.assertEqual((sponsors.sort_order, sponsors.data["body_html"]), (2, "Sponsors"))

    def test_removing_the_referenced_block_reports_a_warning(self):
        intro, _sponsors, contact = self._detail_blocks()

        result = self._approve([intro, contact])

        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn('"sponsors"', result["warnings"][0])
        self.assertFalse(CMSBlock.objects.filter(pk=self.sponsors_id).exists())

    def test_a_proposal_made_before_blocks_had_ids_still_applies(self):
        proposal = cms_actions.propose_cms_page_update(page_id=str(self.page.pk), page_fields={"title": "Partners!"})
        action = SystemIntelligenceActionRequest.objects.get(pk=proposal["action_request"]["id"])
        for snapshot in (action.before_snapshot, action.payload["page"]):
            for block in snapshot["blocks"]:
                block.pop("id")
        action.save()

        result = actions.serialize_action_request(actions.approve_action_request(action.pk, self.admin_user))

        self.assertEqual(result["status"], SystemIntelligenceActionRequest.STATUS_APPLIED)
        # The unchanged blocks keep their ids, so the title change leaves the widget's block in place.
        self.assertEqual(result["warnings"], [])
        self.assertTrue(CMSBlock.objects.filter(pk=self.sponsors_id).exists())

    def test_a_pending_proposal_that_drops_the_referenced_block_predicts_the_warning(self):
        intro, _sponsors, contact = self._detail_blocks()

        proposal = cms_actions.propose_cms_page_update(page_id=str(self.page.pk), blocks=[intro, contact])

        self.assertEqual(len(proposal["action_request"]["warnings"]), 1)
        self.assertTrue(CMSBlock.objects.filter(pk=self.sponsors_id).exists())

    def test_a_proposal_without_ids_marks_no_unchanged_block_as_changed(self):
        blocks = [{key: value for key, value in block.items() if key != "id"} for block in self._detail_blocks()]

        proposal = cms_actions.propose_cms_page_update(page_id=str(self.page.pk), blocks=blocks)

        self.assertEqual(proposal["action_request"]["comparison"]["blocks"], [])
