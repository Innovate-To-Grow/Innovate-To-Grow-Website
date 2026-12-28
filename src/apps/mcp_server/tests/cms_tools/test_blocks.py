"""Block tools: ids kept, widget warnings, validation, history and a rollback snapshot of page + blocks + widgets."""

from unittest.mock import patch

from django.core.cache import cache
from django.utils import timezone

from apps.cms.admin.cms.cms_page import CMSPageAdmin
from apps.cms.models import Sponsor, SponsorYear
from apps.mcp_server.models import McpApproval, McpChange

from .base import CmsToolTestCase, make_blocks_widget, make_page, rich_text


class BlockToolTests(CmsToolTestCase):
    def setUp(self):
        super().setUp()
        self.page = make_page("about", status="draft", published_at=timezone.now())
        self.ids = self.block_ids(self.page)

    def test_replace_keeps_posted_ids_and_records_the_change(self):
        cache.set("cms:page:/about", {"stale": True})
        blocks = [rich_text("C2", id=self.ids[2]), rich_text("New")]

        with self.captureOnCommitCallbacks(execute=True):
            data = self.approved("cms_replace_blocks", slug="about", blocks=blocks)  # it drops two blocks

        self.assertEqual(self.bodies(self.page), ["<p>C2</p>", "<p>New</p>"])
        self.assertEqual(self.block_ids(self.page)[0], self.ids[2])
        self.assertEqual(data["summary"], "Stored 2 blocks.")
        self.assertIsNone(cache.get("cms:page:/about"))
        change = self.last_change()
        self.assertEqual(self.models_in(change.before), ["cms.cmspage"] + ["cms.cmsblock"] * 3)
        self.assertEqual(self.models_in(change.after), ["cms.cmspage"] + ["cms.cmsblock"] * 2)
        self.assertEqual(self.last_log_entry(self.page).change_message, '[{"changed": {"fields": ["blocks"]}}]')

    def test_replace_refuses_an_invalid_list_and_changes_nothing(self):
        message = self.call_error("cms_replace_blocks", slug="about", blocks=[rich_text("ok"), "junk"])

        self.assertIn("Block #2: invalid format.", message)
        self.assertEqual(self.block_ids(self.page), self.ids)

    def test_update_block_with_a_patch_data_or_label(self):
        self.call("cms_update_block", slug="about", block_id=self.ids[1], data_patch={"heading": "Hi"})
        self.assertEqual(self.page.blocks.get(pk=self.ids[1]).data, {"body_html": "<p>B</p>", "heading": "Hi"})

        self.call("cms_update_block", slug="about", block_id=self.ids[1], data={"body_html": "<p>B2</p>"})
        data = self.call("cms_update_block", slug="about", block_id=self.ids[1], admin_label="Middle")

        block = self.page.blocks.get(pk=self.ids[1])
        self.assertEqual((block.data, block.admin_label), ({"body_html": "<p>B2</p>"}, "Middle"))
        self.assertEqual(data["summary"], "Updated block #2 (rich_text).")
        self.assertEqual(self.block_ids(self.page), self.ids)

    def test_unchanged_blocks_do_not_invalidate_the_next_edit(self):
        version = self.page.updated_at.isoformat()
        params = {"slug": "about", "block_id": self.ids[0], "expected_updated_at": version}
        result = self.call("cms_update_block", **params, data_patch={"body_html": "<p>A</p>"})

        self.assertEqual(result["summary"], "Nothing changed.")
        self.assertEqual(result["page"]["updated_at"], version)
        self.assertFalse(McpChange.objects.exists())
        self.call("cms_update_block", **params, data_patch={"body_html": "<p>A updated</p>"})
        self.assertEqual(self.bodies(self.page)[0], "<p>A updated</p>")

    def test_update_block_argument_errors(self):
        both = self.call_error("cms_update_block", slug="about", block_id=self.ids[0], data={}, data_patch={})
        self.assertIn("not both", both)
        self.assertIn("Nothing to change", self.call_error("cms_update_block", slug="about", block_id=self.ids[0]))
        bad_patch = self.call_error("cms_update_block", slug="about", block_id=self.ids[0], data_patch="x")
        self.assertIn("data_patch must be an object", bad_patch)
        missing = self.call_error("cms_update_block", slug="about", block_id="unknown", admin_label="x")
        self.assertIn("no block with id", missing)
        invalid = self.call_error("cms_update_block", slug="about", block_id=self.ids[0], data={"heading": "x"})
        self.assertIn("nothing changed", invalid)
        text = self.call_error("cms_update_block", slug="about", block_id=self.ids[0], data='{"body_html": "<p>x</p>"}')
        self.assertIn("data must be a JSON object, not text.", text)  # R2-F-03: text that spells the object
        self.assertEqual(self.bodies(self.page), ["<p>A</p>", "<p>B</p>", "<p>C</p>"])

    def test_insert_block_at_an_index_or_the_end(self):
        self.call("cms_insert_block", slug="about", index=0, block=rich_text("First", id=self.ids[2]))
        self.call("cms_insert_block", slug="about", block=rich_text("Last"))

        self.assertEqual(self.bodies(self.page), ["<p>First</p>", "<p>A</p>", "<p>B</p>", "<p>C</p>", "<p>Last</p>"])
        self.assertEqual(self.block_ids(self.page)[1:4], self.ids)

    def test_insert_block_argument_errors(self):
        self.assertIn("block must be an object", self.call_error("cms_insert_block", slug="about", block="x"))
        message = self.call_error("cms_insert_block", slug="about", index=9, block=rich_text("x"))
        self.assertIn("from 0 to 3", message)
        listed = self.call_error("cms_insert_block", slug="about", block={"block_type": "rich_text", "data": []})
        self.assertIn("data must be a JSON object, not a list.", listed)

    def test_move_blocks_is_a_permutation(self):
        self.call("cms_move_blocks", slug="about", order=[self.ids[2], self.ids[0], self.ids[1]])

        self.assertEqual(self.block_ids(self.page), [self.ids[2], self.ids[0], self.ids[1]])
        message = self.call_error("cms_move_blocks", slug="about", order=self.ids[:2])
        self.assertIn("every block id", message)

    def test_delete_block_warns_about_a_widget_that_showed_it(self):
        widget = make_blocks_widget(self.page, sort_orders=[0])

        data = self.approved("cms_delete_block", slug="about", block_id=self.ids[0])

        self.assertEqual(self.bodies(self.page), ["<p>B</p>", "<p>C</p>"])
        self.assertEqual(data["summary"], "Deleted block #1 (rich_text).")
        self.assertTrue(data["warnings"])
        self.assertIn("cms.cmsembedwidget", self.models_in(self.last_change().before))
        widget.refresh_from_db()
        self.assertEqual(widget.block_sort_orders, [])

    def test_a_widget_follows_its_block_when_blocks_move(self):
        widget = make_blocks_widget(self.page, sort_orders=[0])

        data = self.call("cms_move_blocks", slug="about", order=[self.ids[1], self.ids[2], self.ids[0]])

        self.assertEqual(data["warnings"], [])
        widget.refresh_from_db()
        self.assertEqual(widget.block_sort_orders, [2])

    def test_a_block_write_moves_updated_at_so_a_stale_read_is_refused(self):
        stale = self.page.updated_at.isoformat()
        self.call("cms_move_blocks", slug="about", order=list(reversed(self.ids)), expected_updated_at=stale)

        message = self.call_error("cms_delete_block", slug="about", block_id=self.ids[0], expected_updated_at=stale)
        self.assertIn("changed since you read it", message)

    def test_a_replacement_needs_the_version_its_list_was_built_from(self):
        """R2-F-02: a whole list built from an older read would put back the old text of every block edited since."""
        stale = self.page.updated_at.isoformat()
        self.call("cms_update_block", slug="about", block_id=self.ids[1], data={"body_html": "<p>B2</p>"})
        old_read = [rich_text(body, id=pk) for body, pk in zip("ABC", self.ids, strict=True)]

        missing, is_error = self.mcp.call_json("cms_replace_blocks", {"slug": "about", "blocks": old_read})
        message = self.call_error("cms_replace_blocks", slug="about", blocks=old_read, expected_updated_at=stale)

        self.assertTrue(is_error)
        self.assertIn("Nothing was changed. Pass expected_updated_at", missing)
        self.assertIn("changed since you read it", message)
        self.assertEqual(self.bodies(self.page), ["<p>A</p>", "<p>B2</p>", "<p>C</p>"])
        listed = {tool["name"]: tool for tool in self.mcp.post("tools/list").json()["result"]["tools"]}
        self.assertEqual(listed["cms_replace_blocks"]["inputSchema"]["required"], ["blocks", "expected_updated_at"])

    def test_refused_without_change_permission(self):
        with patch.object(CMSPageAdmin, "has_change_permission", return_value=False):
            message = self.call_error("cms_delete_block", slug="about", block_id=self.ids[0])

        self.assertIn("does not allow you to change", message)
        self.assertEqual(self.block_ids(self.page), self.ids)
        self.assertFalse(McpApproval.objects.exists())

    def test_block_ids_match_in_any_case(self):
        """A UUID is the same id in upper case (F-21): update, move and delete (its preview included) all find it."""
        upper = [block_id.upper() for block_id in self.ids]

        self.call("cms_update_block", slug="about", block_id=upper[1], admin_label="Middle")
        self.assertEqual(self.page.blocks.get(pk=self.ids[1]).admin_label, "Middle")
        self.call("cms_move_blocks", slug="about", order=[upper[2], upper[0], upper[1]])
        self.assertEqual(self.block_ids(self.page), [self.ids[2], self.ids[0], self.ids[1]])
        data = self.approved("cms_delete_block", slug="about", block_id=upper[0])

        self.assertEqual(data["summary"], "Deleted block #2 (rich_text).")
        self.assertEqual(self.block_ids(self.page), [self.ids[2], self.ids[1]])
        # A deleted block stays unknown in any case, and the error quotes the id as it was sent.
        gone = self.call_error("cms_update_block", slug="about", block_id=upper[0], admin_label="x")
        self.assertIn(f"no block with id '{upper[0]}'", gone)

    def test_a_sponsor_wall_block_names_the_sponsors_it_will_not_show(self):
        """The wall shows a picked sponsor only under a visible year of a sponsor that is not hidden (F-03)."""
        shown = Sponsor.objects.create(name="Shown Co")
        SponsorYear.objects.create(sponsor=shown, year=2026)
        yearless = Sponsor.objects.create(name="Yearless Co")
        hidden = Sponsor.objects.create(name="Hidden Co", is_hidden=True)
        SponsorYear.objects.create(sponsor=hidden, year=2026)
        hidden_year = Sponsor.objects.create(name="Hidden Year Co")
        SponsorYear.objects.create(sponsor=hidden_year, year=2025, is_hidden=True)
        unknown = "00000000-0000-4000-8000-000000000000"
        picked = [str(sponsor.pk).upper() for sponsor in (shown, yearless, hidden, hidden_year)] + [unknown]
        block = {"block_type": "sponsor_custom_wall", "data": {"sponsor_ids": picked}}

        warnings = self.call("cms_insert_block", slug="about", block=block)["warnings"]

        prefix = "Block #4 (sponsor_custom_wall) will not show sponsor"
        self.assertEqual(len(warnings), 4, warnings)
        self.assertIn(f"{prefix} {yearless.pk}: 'Yearless Co' has no visible sponsor year.", warnings[0])
        self.assertIn("update_record with inlines", warnings[0])
        self.assertIn(f"{prefix} {hidden.pk}: 'Hidden Co' is hidden. Unhide it with update_record", warnings[1])
        self.assertIn(f"{prefix} {hidden_year.pk}: 'Hidden Year Co' has no visible sponsor year.", warnings[2])
        self.assertIn(f"{prefix} {unknown}: no sponsor has this id", warnings[3])
        # Every later block write on the page repeats them, until the block picks only sponsors the wall shows.
        data = self.call("cms_update_block", slug="about", block_id=self.ids[0], admin_label="A")
        self.assertEqual(data["warnings"], warnings)
        wall = self.block_ids(self.page)[3]
        data = self.call("cms_update_block", slug="about", block_id=wall, data={"sponsor_ids": [str(shown.pk)]})
        self.assertEqual(data["warnings"], [])
