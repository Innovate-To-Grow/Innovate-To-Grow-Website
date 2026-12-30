from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from apps.cms.models import FooterContent, validate_block_data


class EditorialFieldsTests(SimpleTestCase):
    def test_optional_fields_work_on_existing_blocks_and_accept_empty_text(self):
        validate_block_data("contact_info", {"items": [], "intro": ""})
        validate_block_data("proposal_cards", {"proposals": [], "open_first": False, "background_label": ""})
        validate_block_data("sponsor_wall", {"year_heading": "Partners in {year}"})
        validate_block_data("contact_info", {"items": [{"type": "link", "value": "/visit"}]})

    def test_malformed_fields_fail_before_rendering(self):
        for kind, data in [
            ("contact_info", {"items": [], "intro": 1}),
            ("contact_info", {"items": [{"type": "link", "value": "javascript:alert(1)"}]}),
            ("proposal_cards", {"proposals": [], "open_first": "true"}),
            ("proposal_cards", {"proposals": [], "expand_label": []}),
            ("sponsor_wall", {"year_heading": {"label": "Partners"}}),
        ]:
            with self.subTest(kind=kind, data=data), self.assertRaises(ValidationError):
                validate_block_data(kind, data)

    def test_footer_requires_true_or_false_and_a_single_social_column(self):
        FooterContent(content={"columns": [{"show_social_links": True}, {"hide_title": False}]}).clean()
        for content in [
            [],
            {"columns": [42]},
            {"columns": [{"hide_title": "false"}]},
            {"columns": [{"show_social_links": True}, {"show_social_links": True}]},
        ]:
            with self.subTest(content=content), self.assertRaises(ValidationError):
                FooterContent(content=content).clean()
