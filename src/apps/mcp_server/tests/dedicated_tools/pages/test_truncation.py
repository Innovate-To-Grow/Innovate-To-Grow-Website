"""Read back large CMS data through a separate grant and check what was actually stored."""

from uuid import UUID

from django.test import TestCase

from apps.mcp_server.models import McpApproval
from apps.mcp_server.services.tools.core.results import CUT_MARK, MAX_RESULT_CHARS, to_json

from .base import PageClientsMixin


class PageTruncationTests(PageClientsMixin, TestCase):
    def test_a_partial_faq_must_not_silently_replace_the_list(self):
        items = [
            {
                "question": f"Where is the published information for registration group {i:03d}?",
                "answer_html": "<p>" + "Z" * 170 + "</p>",
            }
            for i in range(245)
        ]
        for tool in ("cms_replace_blocks", "cms_update_block"):
            with self.subTest(tool=tool):
                page, _ = self.draft(tool.replace("_", "-"), "faq_list", {"heading": "FAQ", "items": items})
                self.assertEqual(self.all_blocks(page)[0]["data"]["items"], items)
                original = self.ok(self.writer, "cms_get_page", slug=page.slug)
                self.assertIn("blocks[0].data.items", original["truncated_fields"])
                block = original["blocks"][0]
                self.assertIn(CUT_MARK, block["data"]["items"])
                block["data"]["heading"] = "New heading"
                params = {"slug": page.slug, "expected_updated_at": original["updated_at"]}
                if tool == "cms_replace_blocks":
                    params.update(blocks=[block])
                else:
                    params.update(block_id=block["id"], data=block["data"])
                result, error = self.writer.call_json(tool, params)
                self.assertEqual(len(self.all_blocks(page)[0]["data"]["items"]), len(items))
                self.assertEqual(page.blocks.get().data, {"heading": "FAQ", "items": items})
                self.assertTrue(error, result)
                self.assertIn("Nothing was changed", result)
                self.assertIn("items", result)
                self.assertIn("blocks_as_json", result)
                self.assertFalse(McpApproval.objects.exists())

                self.ok(
                    self.writer,
                    "cms_update_block",
                    slug=page.slug,
                    block_id=block["id"],
                    data_patch={"heading": "New heading"},
                    expected_updated_at=original["updated_at"],
                )
                self.assertEqual(self.all_blocks(page)[0]["data"], {"heading": "New heading", "items": items})
                self.assertEqual(page.blocks.get().data["items"], items)

    def test_omitted_blocks_remain_disclosed_when_the_receipt_needs_more_truncation(self):
        page, result = self.draft("big-meta", "rich_text", {"body_html": "<p>OK</p>"}, meta_description="x" * 66000)
        self.assertEqual(len(self.all_blocks(page)), 1)
        self.assertNotIn("blocks", result["page"])
        self.assertIn("page.blocks", result["truncated_fields"])
        self.assertIn("page.meta_description", result["truncated_fields"])
        self.assertIn("cms_get_page", result["truncation_hint"])
        self.assertIn("blocks_as_json", result["truncation_hint"])

    def test_nested_lists_in_a_patch_are_protected_and_a_complete_edit_still_works(self):
        items = [{"question": f"Item {i}", "answer_html": "x" * 160} for i in range(350)]
        sections = [{"heading": "Details", "items": items}]
        page, _ = self.draft("nested-data", "section_group", {"sections": sections})
        clipped = self.read(page)
        block = clipped["blocks"][0]
        self.assertIn("blocks[0].data.sections[0].items", clipped["truncated_fields"])
        args = {"slug": page.slug, "block_id": block["id"], "data_patch": block["data"]}
        error, refused = self.full.call_json("cms_update_block", args)
        self.assertTrue(refused)
        self.assertIn("data_patch.sections[0].items", error)
        self.assertEqual(page.blocks.get().data["sections"], sections)

        # An intentional change based on a complete read can shorten a list.
        blocks = self.all_blocks(page)
        blocks[0]["data"]["sections"][0]["items"].pop()
        self.ok(
            self.writer, "cms_replace_blocks", slug=page.slug, blocks=blocks, expected_updated_at=clipped["updated_at"]
        )
        self.assertEqual(self.all_blocks(page), blocks)
        self.assertEqual(page.blocks.get().data["sections"][0]["items"], items[:-1])

    def test_hundreds_of_sponsor_warnings_do_not_erase_the_missing_block_notice(self):
        picks = [str(UUID(int=i)) for i in range(1, 446)]
        page, created = self.draft("warning-wall", "sponsor_custom_wall", {"sponsor_ids": picks})
        saved = self.ok(
            self.writer,
            "cms_update_block",
            slug=page.slug,
            block_id=str(page.blocks.get().pk),
            data_patch={"heading": "Partners"},
            expected_updated_at=created["page"]["updated_at"],
        )
        for reply in (created, saved):
            self.assertNotIn("blocks", reply["page"])
            self.assertEqual(reply["page"]["block_count"], 1)
            self.assertEqual(reply["truncated_fields"], ["page.blocks", "warnings (the first 50 of 445 items)"])
            self.assertIn("blocks_as_json", reply["truncation_hint"])
            self.assertLessEqual(len(to_json(reply)), MAX_RESULT_CHARS)
        self.assertEqual(self.all_blocks(page)[0]["data"]["sponsor_ids"], picks)
        self.assertEqual(page.blocks.get().data["sponsor_ids"], picks)
