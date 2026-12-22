"""replace_page_blocks / validate_block_entries: the request-free block writer the editor and the MCP tools share."""

from unittest.mock import patch

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.cms.models import CMSBlock, CMSEmbedWidget, CMSPage
from apps.cms.services.pages.blocks import replace_page_blocks, validate_block_entries


def _entry(body, **extra):
    return {"block_type": "rich_text", "data": {"body_html": body}, **extra}


class ValidateBlockEntriesTests(TestCase):
    def test_a_valid_list_has_no_errors(self):
        self.assertEqual(validate_block_entries([_entry("x"), _entry("y")]), [])

    def test_reports_every_invalid_entry(self):
        errors = validate_block_entries(["junk", {"block_type": "rich_text", "data": {}}, _entry("ok")])

        self.assertEqual(errors[0], "Block #1: invalid format.")
        self.assertTrue(errors[1].startswith("Block #2 (rich_text): "))
        self.assertEqual(len(errors), 2)

    def test_a_non_list_is_refused(self):
        self.assertEqual(validate_block_entries({"a": 1}), ["Invalid blocks data: expected a JSON array."])

    def test_malformed_data_is_a_format_error(self):
        with patch("apps.cms.services.pages.blocks.validate.validate_block_data", side_effect=TypeError):
            errors = validate_block_entries([_entry("x")])

        self.assertEqual(errors, ["Block #1 (rich_text): Invalid block data format."])

    def test_a_validation_error_without_messages_has_a_generic_text(self):
        with patch("apps.cms.services.pages.blocks.validate.validate_block_data", side_effect=ValidationError([])):
            errors = validate_block_entries([_entry("x")])

        self.assertEqual(errors, ["Block #1 (rich_text): Validation error."])


class ReplacePageBlocksTests(TestCase):
    def setUp(self):
        cache.clear()
        self.page = CMSPage.objects.create(slug="host", route="/host", title="Host", status="published")
        self.first = CMSBlock.objects.create(
            page=self.page, block_type="rich_text", sort_order=0, data={"body_html": "A"}
        )
        CMSBlock.objects.create(page=self.page, block_type="rich_text", sort_order=1, data={"body_html": "B"})

    def stored(self):
        return list(self.page.blocks.order_by("sort_order").values_list("data__body_html", "admin_label"))

    def test_replaces_the_blocks_in_order_keeping_posted_ids(self):
        cache.set("cms:page:/host", "stale")

        with self.captureOnCommitCallbacks(execute=True):
            warnings = replace_page_blocks(
                self.page, [_entry("New", admin_label=None), _entry("A", id=str(self.first.pk))]
            )

        self.assertEqual(warnings, [])
        self.assertEqual(self.stored(), [("New", ""), ("A", "")])
        self.assertEqual(self.page.blocks.get(sort_order=1).pk, self.first.pk)
        self.assertIsNone(cache.get("cms:page:/host"))

    def test_an_empty_list_removes_every_block(self):
        self.assertEqual(replace_page_blocks(self.page, []), [])
        self.assertEqual(self.page.blocks.count(), 0)

    def test_an_invalid_entry_raises_and_keeps_the_stored_blocks(self):
        before = self.stored()

        with self.assertRaises(ValidationError) as caught:
            replace_page_blocks(self.page, [_entry("ok"), "junk"])

        self.assertEqual(caught.exception.messages, ["Block #2: invalid format."])
        self.assertEqual(self.stored(), before)

    def test_warns_when_a_widget_loses_its_block(self):
        widget = CMSEmbedWidget(widget_type="blocks", page=self.page, slug="host-widget", block_sort_orders=[0])
        widget.full_clean()
        widget.save()

        warnings = replace_page_blocks(self.page, [_entry("B")])

        self.assertEqual(len(warnings), 1)
        widget.refresh_from_db()
        self.assertEqual(widget.block_sort_orders, [])
