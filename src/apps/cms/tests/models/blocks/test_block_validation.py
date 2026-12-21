"""Tests for CMS block type validation across all 13 block types."""

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase

from apps.cms.models.content.cms.block_types import (
    BLOCK_SCHEMAS,
    BLOCK_TYPE_KEYS,
    normalize_block_data_for_storage,
    validate_block_data,
)


class ValidateBlockDataTests(TestCase):
    def test_unknown_block_type_raises(self):
        with self.assertRaises(ValidationError) as ctx:
            validate_block_data("nonexistent", {})
        self.assertIn("Unknown block type", str(ctx.exception))

    def test_data_must_be_an_object(self):
        """Text that spells the object passed before: a required-key check on text tests for a substring."""
        cases = (('{"body_html": "<p>x</p>"}', "text"), (["body_html"], "a list"), (None, "null"), (3, "a number"))
        for data, kind in (*cases, (True, "true or false")):
            with self.subTest(kind=kind):
                with self.assertRaises(ValidationError) as raised:
                    validate_block_data("rich_text", data)
                self.assertIn(f"Block type 'rich_text': data must be a JSON object, not {kind}.", str(raised.exception))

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

    def test_sponsor_custom_wall_takes_only_optional_fields(self):
        validate_block_data("sponsor_custom_wall", {})
        validate_block_data(
            "sponsor_custom_wall",
            {
                "heading": "2025 Sponsors",
                "show_without_logo": False,
                "years": [1990, 2025, 2100],
                "sponsor_ids": ["7f1c3a3e-2b9b-4d8e-9a59-3f6f0c1d2e4a"],
            },
        )
        validate_block_data("sponsor_custom_wall", {"years": [], "sponsor_ids": []})

    def test_sponsor_custom_wall_heading_must_be_text(self):
        with self.assertRaises(ValidationError) as ctx:
            validate_block_data("sponsor_custom_wall", {"heading": 2025})
        self.assertIn("'heading' must be text", str(ctx.exception))

    def test_sponsor_custom_wall_years_must_be_a_list_of_years(self):
        with self.assertRaises(ValidationError) as ctx:
            validate_block_data("sponsor_custom_wall", {"years": 2025})
        self.assertIn("'years' must be a list", str(ctx.exception))
        for bad in (True, "2025", 1989, 2101, 2025.0, None):
            with self.subTest(year=bad), self.assertRaises(ValidationError) as ctx:
                validate_block_data("sponsor_custom_wall", {"years": [2025, bad]})
            self.assertIn("is not a year between 1990 and 2100", str(ctx.exception))

    def test_sponsor_custom_wall_sponsor_ids_must_be_a_list_of_uuids(self):
        with self.assertRaises(ValidationError) as ctx:
            validate_block_data("sponsor_custom_wall", {"sponsor_ids": "7f1c3a3e-2b9b-4d8e-9a59-3f6f0c1d2e4a"})
        self.assertIn("'sponsor_ids' must be a list", str(ctx.exception))
        for bad in ("not-a-uuid", "", 42, None, {"id": "7f1c3a3e-2b9b-4d8e-9a59-3f6f0c1d2e4a"}):
            with self.subTest(sponsor_id=bad), self.assertRaises(ValidationError) as ctx:
                validate_block_data("sponsor_custom_wall", {"sponsor_ids": [bad]})
            self.assertIn("is not a sponsor id", str(ctx.exception))

    def test_sponsor_year_is_no_longer_a_block_type(self):
        self.assertNotIn("sponsor_year", BLOCK_TYPE_KEYS)
        with self.assertRaises(ValidationError):
            validate_block_data("sponsor_year", {"year": "2025", "sponsors": []})

    def test_sponsor_wall_takes_an_optional_heading_and_logo_switch(self):
        validate_block_data("sponsor_wall", {})
        validate_block_data("sponsor_wall", {"heading": "Our sponsors", "show_without_logo": False})
        with self.assertRaises(ValidationError):
            validate_block_data("sponsor_wall", {"show_without_logo": "no"})

    def test_show_without_logo_must_be_a_bool_on_both_sponsor_walls(self):
        for block_type in ("sponsor_wall", "sponsor_custom_wall"):
            validate_block_data(block_type, {"show_without_logo": True})
            for bad in ("no", 0, 1, None):
                with self.subTest(block_type=block_type, value=bad), self.assertRaises(ValidationError) as ctx:
                    validate_block_data(block_type, {"show_without_logo": bad})
                self.assertIn(
                    f"Block type '{block_type}': 'show_without_logo' must be true or false", str(ctx.exception)
                )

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


class SponsorCustomWallNormalizationTests(SimpleTestCase):
    def test_ids_are_stored_canonical_and_once_years_once(self):
        sponsor_id = "0e3f1c2a-5b6d-4e7f-8a9b-0c1d2e3f4a5b"
        data = {
            "heading": "Picked",
            "years": [2025, 2025, 2024],
            "sponsor_ids": [sponsor_id.upper(), sponsor_id.replace("-", ""), sponsor_id],
        }

        normalized = normalize_block_data_for_storage("sponsor_custom_wall", data)

        self.assertEqual(normalized, {"heading": "Picked", "years": [2025, 2024], "sponsor_ids": [sponsor_id]})
        self.assertEqual(data["years"], [2025, 2025, 2024])

    def test_malformed_data_is_left_as_it_is(self):
        data = {"years": [[2025]], "sponsor_ids": ["not-an-id", {"x": 1}]}
        self.assertEqual(normalize_block_data_for_storage("sponsor_custom_wall", data), data)
        # The assistant's page preview normalizes data before validation refuses anything but an object.
        self.assertEqual(normalize_block_data_for_storage("sponsor_custom_wall", '{"years": []}'), '{"years": []}')
