"""Tests for CMS block type validation across all 13 block types."""

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.cms.models.content.cms.block_types import (
    BLOCK_SCHEMAS,
    BLOCK_TYPE_KEYS,
    validate_block_data,
)


class ValidateBlockDataTests(TestCase):
    def test_unknown_block_type_raises(self):
        with self.assertRaises(ValidationError) as ctx:
            validate_block_data("nonexistent", {})
        self.assertIn("Unknown block type", str(ctx.exception))

    def test_hero_valid_empty_data(self):
        """Hero has no required fields."""
        validate_block_data("hero", {})

    def test_hero_valid_with_optional_fields(self):
        validate_block_data("hero", {"heading": "Welcome", "subheading": "Hello", "image_url": "/img.jpg"})

    def test_rich_text_requires_body_html(self):
        with self.assertRaises(ValidationError):
            validate_block_data("rich_text", {})

    def test_rich_text_valid(self):
        validate_block_data("rich_text", {"body_html": "<p>Content</p>"})

    def test_faq_list_requires_items(self):
        with self.assertRaises(ValidationError):
            validate_block_data("faq_list", {})

    def test_faq_list_valid(self):
        validate_block_data("faq_list", {"items": [{"question": "Q1", "answer": "A1"}]})

    def test_link_list_requires_items(self):
        with self.assertRaises(ValidationError):
            validate_block_data("link_list", {})

    def test_cta_group_requires_items(self):
        with self.assertRaises(ValidationError):
            validate_block_data("cta_group", {})

    def test_image_text_requires_body_html(self):
        with self.assertRaises(ValidationError):
            validate_block_data("image_text", {})

    def test_image_text_valid(self):
        validate_block_data("image_text", {"body_html": "<p>Text</p>", "image_url": "/img.jpg"})

    def test_notice_requires_body_html(self):
        with self.assertRaises(ValidationError):
            validate_block_data("notice", {})

    def test_contact_info_requires_items(self):
        with self.assertRaises(ValidationError):
            validate_block_data("contact_info", {})

    def test_section_group_requires_sections(self):
        with self.assertRaises(ValidationError):
            validate_block_data("section_group", {})

    def test_table_requires_columns_and_rows(self):
        with self.assertRaises(ValidationError):
            validate_block_data("table", {})
        with self.assertRaises(ValidationError):
            validate_block_data("table", {"columns": ["Name"]})

    def test_table_valid(self):
        validate_block_data("table", {"columns": ["Name", "Value"], "rows": [["A", "1"]]})

    def test_numbered_list_requires_items(self):
        with self.assertRaises(ValidationError):
            validate_block_data("numbered_list", {})

    def test_proposal_cards_requires_proposals(self):
        with self.assertRaises(ValidationError):
            validate_block_data("proposal_cards", {})

    def test_navigation_grid_requires_items(self):
        with self.assertRaises(ValidationError):
            validate_block_data("navigation_grid", {})

    def test_sponsor_year_requires_year_and_sponsors(self):
        with self.assertRaises(ValidationError):
            validate_block_data("sponsor_year", {})
        with self.assertRaises(ValidationError):
            validate_block_data("sponsor_year", {"year": "", "sponsors": []})
        with self.assertRaises(ValidationError):
            validate_block_data("sponsor_year", {"year": "2025", "sponsors": [{}]})

    def test_sponsor_year_valid(self):
        validate_block_data(
            "sponsor_year",
            {
                "year": "2025",
                "sponsors": [
                    {
                        "name": "Acme Labs",
                        "logo_url": "/media/cms/assets/acme.svg",
                        "website": "https://example.com",
                    }
                ],
            },
        )

    def test_sponsor_year_sponsors_must_be_list(self):
        with self.assertRaises(ValidationError) as ctx:
            validate_block_data("sponsor_year", {"year": "2025", "sponsors": "not-a-list"})
        self.assertIn("'sponsors' to be a list", str(ctx.exception))

    def test_sponsor_year_each_sponsor_must_be_object(self):
        with self.assertRaises(ValidationError) as ctx:
            validate_block_data("sponsor_year", {"year": "2025", "sponsors": ["plain string"]})
        self.assertIn("must be an object", str(ctx.exception))

    def test_sponsor_year_rejects_unsafe_logo_url_and_website(self):
        for key in ("logo_url", "website"):
            with self.subTest(key=key), self.assertRaises(ValidationError) as ctx:
                validate_block_data(
                    "sponsor_year",
                    {"year": "2025", "sponsors": [{"name": "Acme", key: "javascript:alert(1)"}]},
                )
            self.assertIn("unsafe scheme", str(ctx.exception))

    def test_sponsor_year_allows_empty_logo_url_and_website(self):
        validate_block_data(
            "sponsor_year", {"year": "2025", "sponsors": [{"name": "Acme", "logo_url": "", "website": ""}]}
        )

    def test_sponsor_wall_takes_an_optional_heading_and_logo_switch(self):
        validate_block_data("sponsor_wall", {})
        validate_block_data("sponsor_wall", {"heading": "Our sponsors", "show_without_logo": False})
        with self.assertRaises(ValidationError):
            validate_block_data("sponsor_wall", {"show_without_logo": "no"})

    def test_link_list_non_list_items_is_accepted_without_url_checks(self):
        # items provided but not a list -> URL validation is skipped, no error.
        validate_block_data("link_list", {"items": "not-a-list"})

    def test_link_list_non_dict_item_is_skipped(self):
        # A non-dict entry is skipped rather than raising.
        validate_block_data("link_list", {"items": ["not-a-dict", {"label": "ok", "url": "https://x"}]})

    def test_contact_info_non_list_items_is_accepted(self):
        validate_block_data("contact_info", {"items": "not-a-list"})

    def test_all_block_types_have_schemas(self):
        """Every block type in BLOCK_TYPE_KEYS must have a corresponding schema."""
        for key in BLOCK_TYPE_KEYS:
            self.assertIn(key, BLOCK_SCHEMAS, f"Missing schema for block type '{key}'")
