"""cms_create_page: the admin add form, the blocks, history and a rollback snapshot with an empty before."""

from unittest.mock import patch

from django.contrib.admin.models import ADDITION

from apps.cms.admin.cms.cms_page import CMSPageAdmin
from apps.cms.models import CMSPage, Sponsor

from .base import CmsToolTestCase, rich_text


class CreatePageTests(CmsToolTestCase):
    def test_creates_a_draft_with_its_blocks(self):
        data = self.call(
            "cms_create_page",
            slug="programs-2027",
            route="programs/2027/",
            title="Programs 2027",
            blocks=[rich_text("Intro", admin_label="Intro"), rich_text("More")],
        )

        page = CMSPage.objects.get(slug="programs-2027")
        self.assertEqual((page.route, page.status), ("/programs/2027", "draft"))
        self.assertEqual(self.bodies(page), ["<p>Intro</p>", "<p>More</p>"])
        self.assertEqual(data["page"]["blocks"][0]["admin_label"], "Intro")
        self.assertEqual(self.last_log_entry(page).action_flag, ADDITION)
        change = self.last_change()
        self.assertEqual((change.operation, change.before, change.object_pk), ("create", [], str(page.pk)))
        self.assertEqual(self.models_in(change.after), ["cms.cmspage", "cms.cmsblock", "cms.cmsblock"])

    def test_creates_a_published_page_without_blocks(self):
        self.approved(
            "cms_create_page", slug="faq", route="/faq", title="FAQ", status="published", meta_description="Q"
        )

        page = CMSPage.objects.get(slug="faq")
        self.assertEqual((page.status, page.blocks.count()), ("published", 0))
        self.assertIsNotNone(page.published_at)

    def test_an_invalid_block_refuses_the_whole_page(self):
        message = self.call_error(
            "cms_create_page", slug="bad", route="/bad", title="Bad", blocks=[rich_text("ok"), {"block_type": "nope"}]
        )

        self.assertIn("Block #2 (nope)", message)
        self.assertFalse(CMSPage.objects.filter(slug="bad").exists())

    def test_a_new_page_warns_about_sponsors_its_wall_will_not_show(self):
        sponsor = Sponsor.objects.create(name="Yearless Co")
        wall = {"block_type": "sponsor_custom_wall", "data": {"heading": "Thanks", "sponsor_ids": [str(sponsor.pk)]}}

        data = self.call(
            "cms_create_page", slug="thanks", route="/thanks", title="Thanks", blocks=[rich_text("Hi"), wall]
        )

        self.assertEqual(len(data["warnings"]), 1, data["warnings"])
        expected = f"Block #2 (sponsor_custom_wall) will not show sponsor {sponsor.pk}: 'Yearless Co' has no visible"
        self.assertIn(expected, data["warnings"][0])

    def test_form_errors_refuse_the_page(self):
        message = self.call_error("cms_create_page", slug="has space", route="/x", title="X")

        self.assertIn("slug:", message)

    def test_refused_without_add_permission(self):
        with patch.object(CMSPageAdmin, "has_add_permission", return_value=False):
            message = self.call_error("cms_create_page", slug="x", route="/x", title="X")

        self.assertIn("does not allow you to add", message)
