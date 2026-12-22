"""Removing CMS blocks needs an Admin's approval: a replacement that removes blocks (counted the way the save keeps
them) asks first, cms_delete_block is a full-access tool, and neither changes anything before the approval."""

from django.utils import timezone

from apps.mcp_server.models import McpApproval, McpCallLog, McpChange, McpConnection

from ..helpers import McpTestClient, make_connection, make_token
from .base import CmsToolTestCase, make_blocks_widget, make_page, rich_text


class BlockRemovalGateTests(CmsToolTestCase):
    def setUp(self):
        super().setUp()
        self.page = make_page("about")
        self.ids = self.block_ids(self.page)

    def assert_unchanged(self):
        self.assertEqual(self.block_ids(self.page), self.ids)
        self.assertFalse(McpChange.objects.exists())

    def test_a_replacement_that_drops_blocks_asks_first(self):
        data = self.call("cms_replace_blocks", slug="about", blocks=[rich_text("A2", id=self.ids[0])])

        self.assertEqual(data["status"], "approval_required")
        self.assertEqual(data["reason"], "Removes 2 block(s) from a CMS page.")
        preview = data["preview"]
        self.assertEqual([block["id"] for block in preview["removed_blocks"]], self.ids[1:])
        self.assertEqual([block["position"] for block in preview["removed_blocks"]], [2, 3])
        self.assertEqual((preview["blocks_after"], preview["page"]["route"]), (1, "/about"))
        self.assertIn("approval_url", data)
        self.assert_unchanged()
        self.assertEqual(self.last_call().status, McpCallLog.Status.APPROVAL_REQUIRED)

    def test_emptying_the_page_says_so_and_runs_once_approved(self):
        data = self.call("cms_replace_blocks", slug="about", blocks=[])
        self.assertIn("Leaves the page with no content.", data["reason"])

        result = self.approved("cms_replace_blocks", slug="about", blocks=[])

        self.assertEqual(result["summary"], "Stored 0 blocks.")
        self.assertEqual(self.block_ids(self.page), [])
        self.assertEqual(McpApproval.objects.get().status, McpApproval.Status.USED)

    def test_a_shorter_list_without_ids_counts_what_leaves_the_page(self):
        data = self.call("cms_replace_blocks", slug="about", blocks=[rich_text("A"), rich_text("C2")])

        self.assertEqual(data["reason"], "Removes 1 block(s) from a CMS page.")
        preview = data["preview"]  # A is kept by its unchanged content; C2 is stored as a new block
        self.assertEqual([block["id"] for block in preview["removed_blocks"]], self.ids[1:])
        self.assertEqual((preview["blocks_before"], preview["new_blocks"], preview["blocks_after"]), (3, 1, 2))
        self.assert_unchanged()

    def test_reordering_live_blocks_requires_approval(self):
        blocks = [rich_text("C", id=self.ids[2]), rich_text("A", id=self.ids[0]), rich_text("B", id=self.ids[1])]

        data = self.approved("cms_replace_blocks", slug="about", blocks=[*blocks, rich_text("New")])

        self.assertEqual(data["summary"], "Stored 4 blocks.")
        self.assertEqual(self.block_ids(self.page)[:3], [self.ids[2], self.ids[0], self.ids[1]])
        self.assertTrue(McpApproval.objects.exists())

    def test_an_invalid_list_is_refused_without_asking(self):
        message = self.call_error("cms_replace_blocks", slug="about", blocks=["junk"])

        self.assertIn("Block #1: invalid format.", message)
        self.assertIn("[] removes them all", self.call_error("cms_replace_blocks", slug="about", blocks="junk"))
        self.assertFalse(McpApproval.objects.exists())
        self.assert_unchanged()

    def test_delete_block_previews_the_block(self):
        data = self.call("cms_delete_block", slug="about", block_id=self.ids[1])

        self.assertEqual(data["reason"], "Removes a block from a CMS page.")
        preview = data["preview"]
        self.assertEqual(preview["action"], "Remove block #2 from the CMS page at /about")
        self.assertEqual((preview["block"]["id"], preview["block"]["block_type"]), (self.ids[1], "rich_text"))
        self.assertEqual(preview["blocks_after"], 2)
        self.assert_unchanged()

    def test_an_approved_delete_runs_once(self):
        self.approved("cms_delete_block", slug="about", block_id=self.ids[1])

        message = self.call_error("cms_delete_block", slug="about", block_id=self.ids[1])

        self.assertIn("no block with id", message)
        self.assertEqual(self.block_ids(self.page), [self.ids[0], self.ids[2]])
        self.assertEqual(list(McpApproval.objects.values_list("status", flat=True)), [McpApproval.Status.USED])

    def test_a_stale_read_is_refused_before_anyone_is_asked(self):
        stale = "2020-01-01T00:00:00+00:00"

        message = self.call_error("cms_delete_block", slug="about", block_id=self.ids[0], expected_updated_at=stale)

        self.assertIn("changed since you read it", message)
        self.assertFalse(McpApproval.objects.exists())


class WriteAccessTests(CmsToolTestCase):
    """A read-and-edit connection may edit a draft, but may not remove formerly published blocks."""

    def setUp(self):
        super().setUp()
        self.page = make_page("about", status="draft", published_at=timezone.now())
        self.ids = self.block_ids(self.page)
        connection = make_connection(self.admin, access_level=McpConnection.AccessLevel.WRITE)
        self.mcp = McpTestClient(make_token(connection))

    def replace(self, *blocks, slug="about") -> dict:
        data = self.call("cms_replace_blocks", slug=slug, blocks=list(blocks))
        self.assertEqual(data["summary"], f"Stored {len(blocks)} blocks.")
        self.assertEqual(self.last_call().status, McpCallLog.Status.SUCCESS)
        self.assertFalse(McpApproval.objects.exists())
        return data

    def refused(self, *blocks, slug="about") -> str:
        message = self.call_error("cms_replace_blocks", slug=slug, blocks=list(blocks))
        self.assertEqual(self.last_call().status, McpCallLog.Status.DENIED)
        self.assertFalse(McpApproval.objects.exists())
        return message

    def test_unchanged_content_sent_without_ids_keeps_every_block(self):
        self.replace(rich_text("A"), rich_text("B"), rich_text("C"))

        self.assertEqual(self.block_ids(self.page), self.ids)

    def test_one_block_edited_without_ids_replaces_only_that_block(self):
        self.replace(rich_text("A"), rich_text("B2"), rich_text("C"))

        self.assertEqual(self.block_ids(self.page)[0::2], self.ids[0::2])  # A and C keep their ids
        self.assertEqual(self.bodies(self.page), ["<p>A</p>", "<p>B2</p>", "<p>C</p>"])

    def test_upper_case_ids_are_the_same_blocks(self):
        self.replace(*(rich_text(body + "2", id=pk.upper()) for body, pk in zip("ABC", self.ids, strict=True)))

        self.assertEqual(self.block_ids(self.page), self.ids)
        self.assertEqual(self.bodies(self.page), ["<p>A2</p>", "<p>B2</p>", "<p>C2</p>"])

    def test_ids_only_on_the_unchanged_blocks(self):
        self.replace(rich_text("A", id=self.ids[0]), rich_text("B2"), rich_text("C", id=self.ids[2]))

        self.assertEqual(self.block_ids(self.page)[0::2], self.ids[0::2])  # A and C keep their ids
        self.assertEqual(self.bodies(self.page)[1], "<p>B2</p>")

    def test_dropping_blocks_is_refused_with_what_works_instead(self):
        message = self.refused(rich_text("A", id=self.ids[0]))

        self.assertIn("(Removes 2 block(s) from a CMS page.)", message)
        removed = f"#2 rich_text (id {self.ids[1]}) and #3 rich_text (id {self.ids[2]})."
        self.assertIn(f"The list has 1 block(s) and the page has 3, so the save would not keep {removed}", message)
        self.assertIn("keep all 3 of the page's blocks in the list, each with its id, or edit blocks", message)
        self.assertIn("with cms_update_block. To make the destructive change itself, ask the user", message)
        self.assertIn("Read, edit and destructive", message)
        self.assertEqual(self.block_ids(self.page), self.ids)

    def test_an_empty_list_is_refused_naming_at_most_ten_blocks(self):
        make_page("long", bodies=[str(number) for number in range(12)])

        message = self.refused(slug="long")

        self.assertIn("(Removes 12 block(s) from a CMS page. Leaves the page with no content.)", message)
        self.assertIn(", #10 rich_text (id ", message)
        self.assertIn(") and 2 more. A block is kept when", message)

    def test_a_block_an_embed_widget_shows_must_keep_its_id(self):
        make_blocks_widget(self.page, sort_orders=[0])
        blocks = [rich_text("A2"), rich_text("B", id=self.ids[1]), rich_text("C", id=self.ids[2])]

        message = self.refused(*blocks)

        self.assertIn("(Takes 1 block(s) out of the embed widgets that show them.)", message)
        self.assertIn(f'#1 rich_text (id {self.ids[0]}; shown by embed widget "partners-widget")', message)
        self.assertIn("resend its id with the new content, or edit it with cms_update_block", message)
        self.assertEqual(self.block_ids(self.page), self.ids)
        self.assertEqual(self.replace({**blocks[0], "id": self.ids[0]}, *blocks[1:])["warnings"], [])

    def test_a_draft_that_was_never_published_may_lose_blocks(self):
        draft = make_page("draft", status="draft")

        self.replace(rich_text("A2"), slug="draft")

        self.assertEqual(self.bodies(draft), ["<p>A2</p>"])

    def test_a_draft_that_was_published_before_still_asks(self):
        make_page("paused", status="draft", published_at=timezone.now())

        self.assertIn("(Removes 2 block(s) from a CMS page.)", self.refused(rich_text("A"), slug="paused"))

    def test_delete_block_is_not_offered(self):
        message = self.call_error("cms_delete_block", slug="about", block_id=self.ids[0])

        self.assertIn("does not cover cms_delete_block", message)
        self.assertEqual(self.block_ids(self.page), self.ids)

    def test_edits_that_keep_every_block_still_work(self):
        self.call("cms_update_block", slug="about", block_id=self.ids[0], data={"body_html": "<p>A2</p>"})
        self.call("cms_move_blocks", slug="about", order=list(reversed(self.ids)))

        self.assertEqual(self.bodies(self.page), ["<p>C</p>", "<p>B</p>", "<p>A2</p>"])
