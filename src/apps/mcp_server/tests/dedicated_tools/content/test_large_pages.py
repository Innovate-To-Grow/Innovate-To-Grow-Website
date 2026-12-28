"""A fresh timestamp alone does not tell an agent whether it received every block."""

import json

from apps.cms.models import CMSBlock
from apps.mcp_server.models import McpApproval, McpChange, McpConnection
from apps.mcp_server.services.tools.core.results import MAX_RESULT_CHARS, to_json

from ...cms_tools.base import CmsToolTestCase, make_page


class LargePageTests(CmsToolTestCase):
    def setUp(self):
        super().setUp()
        self.page = make_page(status="draft", bodies=())
        CMSBlock.objects.bulk_create(
            CMSBlock(
                page=self.page,
                block_type="rich_text",
                sort_order=index,
                data={"body_html": f"<p>{index:03} {'Z' * 155}</p>"},
            )
            for index in range(245)
        )
        self.ids = self.block_ids(self.page)

    def test_a_clipped_list_cannot_replace_a_fresh_draft_even_with_the_current_version(self):
        for level in (McpConnection.AccessLevel.WRITE, McpConnection.AccessLevel.FULL):
            with self.subTest(level=level):
                self.connection.access_level = level
                self.connection.save()
                read = self.call("cms_get_page", slug="about")
                self.assertEqual(len(read["blocks"]), 50)
                self.assertIn("blocks (the first 50 of 245 items)", read["truncated_fields"])
                message = self.call_error(
                    "cms_replace_blocks", slug="about", blocks=read["blocks"], expected_updated_at=read["updated_at"]
                )
                self.assertIn("245", message)
                self.assertIn("50", message)
                self.assertIn("blocks_as_json", message)
                self.assertIn("remove_block_ids", message)
                self.assertEqual(self.block_ids(self.page), self.ids)
                self.assertEqual(self.call("cms_get_page", slug="about")["updated_at"], read["updated_at"])
                self.assertFalse(McpChange.objects.exists())
                self.assertFalse(McpApproval.objects.exists())

    def test_an_edited_prefix_and_an_incorrect_deletion_list_are_refused(self):
        read = self.call("cms_get_page", slug="about")
        blocks = read["blocks"][:-1]
        blocks[0]["data"]["body_html"] = "<p>Edited</p>"
        for case, options in (
            ("missing", {}),
            ("null", {"remove_block_ids": None}),
            ("empty", {"remove_block_ids": []}),
            ("wrong IDs", {"remove_block_ids": self.ids[48:-1]}),
            ("duplicate", {"remove_block_ids": [*self.ids[49:], self.ids[-1]]}),
            ("text", {"remove_block_ids": "all"}),
        ):
            with self.subTest(case=case):
                message = self.call_error(
                    "cms_replace_blocks",
                    slug="about",
                    blocks=blocks,
                    expected_updated_at=read["updated_at"],
                    **options,
                )
                self.assertIn("Nothing was changed", message)
                self.assertIn("remove_block_ids", message)
        self.assertEqual(self.block_ids(self.page), self.ids)
        self.assertNotEqual(self.bodies(self.page)[0], "<p>Edited</p>")

    def test_stripping_ids_or_padding_a_partial_list_cannot_hide_missing_blocks(self):
        read = self.call("cms_get_page", slug="about")
        prefix = [{"block_type": entry["block_type"], "data": entry["data"]} for entry in read["blocks"]]
        for blocks in (prefix, prefix + [prefix[0]] * (len(self.ids) - len(prefix))):
            with self.subTest(length=len(blocks)):
                message = self.call_error(
                    "cms_replace_blocks", slug="about", blocks=blocks, expected_updated_at=read["updated_at"]
                )
                self.assertIn("remove_block_ids", message)
        self.assertEqual(self.block_ids(self.page), self.ids)

    def test_read_all_blocks_edit_and_intentionally_remove_one(self):
        self.connection.access_level = McpConnection.AccessLevel.WRITE
        self.connection.save(update_fields=["access_level"])
        read = self.call("cms_get_page", slug="about")
        self.assertEqual(read["block_count"], 245)
        self.assertIn("blocks_as_json", read["truncation_hint"])
        parts, offset = [], 0
        while offset is not None:
            part = self.call("cms_get_page", slug="about", blocks_as_json=True, offset=offset)
            self.assertEqual(part["updated_at"], read["updated_at"])
            self.assertEqual(part["offset"], offset)
            self.assertLessEqual(len(to_json(part)), MAX_RESULT_CHARS)
            parts.append(part["chunk"])
            offset = part["next_offset"]
            if offset is not None:
                self.assertGreater(offset, part["offset"])
        self.assertGreater(len(parts), 1)
        blocks = json.loads("".join(parts))
        self.assertEqual([block["id"] for block in blocks], self.ids)
        self.assertEqual([block["data"]["body_html"] for block in blocks], self.bodies(self.page))
        blocks[-1]["data"]["body_html"] = "<p>Tail edited</p>"
        saved = self.call("cms_replace_blocks", slug="about", expected_updated_at=read["updated_at"], blocks=blocks)
        self.assertEqual(self.block_ids(self.page), self.ids)
        self.assertEqual(self.bodies(self.page)[-1], "<p>Tail edited</p>")
        self.call(
            "cms_replace_blocks",
            slug="about",
            expected_updated_at=saved["page"]["updated_at"],
            blocks=blocks[1:],
            remove_block_ids=[self.ids[0]],
        )
        self.assertEqual(self.block_ids(self.page), self.ids[1:])
        self.assertFalse(McpApproval.objects.exists())

    def test_explicit_removals_still_need_live_approval(self):
        self.page.status = "published"
        self.page.save()
        read = self.call("cms_get_page", slug="about")
        args = {"slug": "about", "blocks": read["blocks"], "expected_updated_at": read["updated_at"]}
        self.assertIn("remove_block_ids", self.call_error("cms_replace_blocks", **args))
        self.assertFalse(McpApproval.objects.exists())
        self.approved("cms_replace_blocks", **args, remove_block_ids=self.ids[50:])
        self.assertEqual(self.block_ids(self.page), self.ids[:50])

    def test_a_write_receipt_cannot_offer_a_partial_list_when_the_page_itself_fits(self):
        # The summary alone can tip the response over the cap. Keep each text short enough to trigger a list cut.
        page = make_page("border", status="draft", bodies=["ok"] * 200)
        read = self.call("cms_get_page", slug=page.slug)
        padding, extra = divmod(MAX_RESULT_CHARS - len(to_json(read)) - 35, len(read["blocks"]))
        for index, block in enumerate(read["blocks"]):
            block["data"]["body_html"] = "<p>ok" + "x" * (padding + (index < extra)) + "</p>"
        saved = self.call(
            "cms_replace_blocks", slug=page.slug, blocks=read["blocks"], expected_updated_at=read["updated_at"]
        )
        self.assertEqual(saved["truncated_fields"], ["page.blocks"])
        self.assertNotIn("blocks", saved["page"])
        self.assertIn("cms_get_page", saved["truncation_hint"])
        current = self.call("cms_get_page", slug=page.slug)
        self.assertEqual(current["updated_at"], saved["page"]["updated_at"])
        self.assertEqual(current["blocks"], read["blocks"])

    def test_chunk_mode_validates_arguments_and_advertises_how_to_recover(self):
        listed = {
            tool["name"]: tool["inputSchema"]["properties"]
            for tool in self.mcp.post("tools/list").json()["result"]["tools"]
        }
        self.assertIn("blocks_as_json", listed["cms_get_page"])
        self.assertIn("remove_block_ids", listed["cms_replace_blocks"])
        for args in ({"blocks_as_json": "yes"}, {"blocks_as_json": True, "block_id": self.ids[0]}):
            self.assertIn("blocks_as_json", self.call_error("cms_get_page", slug="about", **args))
        self.assertIn("past the end", self.call_error("cms_get_page", slug="about", blocks_as_json=True, offset=10**6))
