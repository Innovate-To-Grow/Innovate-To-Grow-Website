"""D-9: cms_duplicate_page, the page list's Duplicate action for one page, at write access: a draft copy with every
block at a free <slug>-copy route, logged in the admin history and removed again by a rollback."""

from unittest.mock import patch

from django.contrib.admin.models import ADDITION, LogEntry
from django.core.exceptions import ValidationError

from apps.cms.admin.cms.cms_page import CMSPageAdmin
from apps.cms.models import CMSBlock, CMSPage
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.audit.rollback import rollback_call

from ...cms_tools.base import CmsToolTestCase, make_page


class DuplicatePageTests(CmsToolTestCase):
    def setUp(self):
        super().setUp()
        self.connection.access_level = "write"
        self.connection.save(update_fields=["access_level"])
        self.page = make_page("about", bodies=("A", "B"))
        # The migrations seed pages of their own (the acknowledgement page): count only what the tests touch.
        self.seeded = set(CMSPage.objects.exclude(pk=self.page.pk).values_list("slug", flat=True))
        self.blocks = CMSBlock.objects.count()

    def slugs(self) -> list[str]:
        return sorted(set(CMSPage.objects.values_list("slug", flat=True)) - self.seeded)

    def test_the_copy_is_a_draft_with_every_block(self):
        data = self.call("cms_duplicate_page", page_id=str(self.page.pk))

        copy = CMSPage.objects.get(slug="about-copy")
        self.assertEqual((copy.route, copy.status, copy.title), ("/about-copy", "draft", "About (Copy)"))
        self.assertEqual(self.bodies(copy), self.bodies(self.page))
        self.assertEqual((data["source_id"], data["page"]["id"]), (str(self.page.pk), str(copy.pk)))
        self.assertEqual((data["block_count"], data["page"]["status"]), (2, "draft"))
        self.assertTrue(LogEntry.objects.filter(object_id=str(copy.pk), action_flag=ADDITION).exists())
        self.assertEqual(self.call("cms_duplicate_page", slug="about")["page"]["slug"], "about-copy-2")

    def test_a_rollback_removes_the_copy_and_its_blocks(self):
        self.call("cms_duplicate_page", route="/about")
        call = McpCallLog.objects.latest("created_at")
        self.assertEqual(call.reversibility, McpCallLog.Reversibility.FULL)

        rollback_call(call, actor=self.admin)

        self.assertEqual(self.slugs(), ["about"])
        self.assertEqual(CMSBlock.objects.count(), self.blocks)

    def test_refusals_change_nothing(self):
        self.assertIn("No CMS page matches", self.call_error("cms_duplicate_page", slug="missing"))
        with patch.object(CMSPageAdmin, "has_add_permission", return_value=False):
            self.assertIn("does not allow you to add", self.call_error("cms_duplicate_page", slug="about"))
        refusal = ValidationError({"slug": ['Could not find an unused copy slug for "about".']})
        with patch("apps.mcp_server.services.tools.content.pages.copy_page", side_effect=refusal):
            message = self.call_error("cms_duplicate_page", slug="about")

        self.assertIn('I2G Admin could not copy "About": Could not find an unused copy slug', message)
        self.assertEqual(self.slugs(), ["about"])
        self.assertEqual(CMSBlock.objects.count(), self.blocks)
