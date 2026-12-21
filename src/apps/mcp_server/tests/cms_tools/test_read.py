"""cms_list_pages, cms_get_page, cms_block_types and cms_check_route."""

from unittest.mock import patch

from django.test import override_settings

from apps.cms.admin.cms.cms_page import CMSPageAdmin
from apps.cms.models import BLOCK_TYPE_CHOICES, CMSPage, RouteRedirect

from .base import CmsToolTestCase, make_page


class ListPagesTests(CmsToolTestCase):
    def setUp(self):
        super().setUp()
        # Migrations may seed pages; ours sort first.
        self.seeded = CMSPage.objects.count()
        self.about = make_page("about", sort_order=-2)
        self.draft = make_page("news-draft", status="draft", bodies=(), sort_order=-1)

    def test_lists_pages_with_their_block_counts(self):
        data = self.call("cms_list_pages", limit=2)

        self.assertEqual(data["total"], self.seeded + 2)
        self.assertEqual([(p["slug"], p["block_count"]) for p in data["pages"]], [("about", 3), ("news-draft", 0)])

    def test_filters_by_status_and_search_query(self):
        self.assertEqual([p["slug"] for p in self.call("cms_list_pages", status="draft")["pages"]], ["news-draft"])
        self.assertEqual([p["slug"] for p in self.call("cms_list_pages", query="abou")["pages"]], ["about"])

    def test_pages_through_with_limit_and_offset(self):
        data = self.call("cms_list_pages", limit=1, offset=1)

        self.assertEqual((data["limit"], data["offset"], data["total"]), (1, 1, self.seeded + 2))
        self.assertEqual([p["slug"] for p in data["pages"]], ["news-draft"])

    def test_a_bad_limit_falls_back_to_the_default(self):
        self.assertEqual(self.call("cms_list_pages", limit="many", offset=-4)["limit"], 50)

    def test_refused_without_view_permission(self):
        with patch.object(CMSPageAdmin, "has_view_or_change_permission", return_value=False):
            message = self.call_error("cms_list_pages")
        self.assertIn("does not allow you to view", message)


class GetPageTests(CmsToolTestCase):
    def setUp(self):
        super().setUp()
        self.page = make_page("about")

    @override_settings(FRONTEND_URL="https://i2g.example.edu/")
    def test_reads_the_page_and_its_blocks_by_any_reference(self):
        for reference in ({"page_id": str(self.page.pk)}, {"slug": "about"}, {"route": "about/"}):
            data = self.call("cms_get_page", **reference)
            self.assertEqual(data["id"], str(self.page.pk))

        self.assertEqual(data["public_url"], "https://i2g.example.edu/about")
        self.assertTrue(data["admin_url"].endswith(f"/admin/cms/cmspage/{self.page.pk}/change/"))
        self.assertEqual([b["data"]["body_html"] for b in data["blocks"]], ["<p>A</p>", "<p>B</p>", "<p>C</p>"])
        self.assertEqual(data["blocks"][0]["id"], self.block_ids(self.page)[0])

    @override_settings(FRONTEND_URL="")
    def test_no_public_url_without_a_frontend_url(self):
        self.assertIsNone(self.call("cms_get_page", slug="about")["public_url"])

    def test_reference_errors(self):
        self.assertIn("page_id, slug or route", self.call_error("cms_get_page"))
        self.assertIn("is not a page id", self.call_error("cms_get_page", page_id="nope"))
        self.assertIn("No CMS page matches", self.call_error("cms_get_page", slug="missing"))
        path = self.call_error("cms_get_page", slug="/about")  # a path sent as the slug
        self.assertEqual(path, "No CMS page has the slug '/about'. A path such as /about goes in route, not slug.")


class BlockTypesTests(CmsToolTestCase):
    def test_lists_every_type_with_its_keys(self):
        types = {item["block_type"]: item for item in self.call("cms_block_types")["block_types"]}

        self.assertEqual(len(types), len(BLOCK_TYPE_CHOICES))
        self.assertEqual(types["rich_text"]["required"], ["body_html"])
        self.assertEqual(types["rich_text"]["label"], "Rich Text")


class CheckRouteTests(CmsToolTestCase):
    def test_a_free_route_is_available(self):
        data = self.call("cms_check_route", route="brand-new/")

        self.assertEqual(data, {"route": "/brand-new", "available": True, "conflicts": []})

    def test_another_pages_route_conflicts_but_the_pages_own_does_not(self):
        page = make_page("about")

        self.assertFalse(self.call("cms_check_route", route="/about")["available"])
        self.assertTrue(self.call("cms_check_route", route="/about", page_id=str(page.pk))["available"])

    def test_a_redirect_source_conflicts(self):
        make_page("about")
        RouteRedirect.objects.create(source_path="/old-about", destination_path="/about", is_active=True)

        data = self.call("cms_check_route", route="/old-about")

        self.assertFalse(data["available"])
        self.assertTrue(data["conflicts"][0]["message"])
