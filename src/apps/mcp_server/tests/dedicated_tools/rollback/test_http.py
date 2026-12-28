"""Exercise the rollback races with OAuth consent, approved MCP calls and browser POSTs over HTTP."""

from unittest import skipUnless
from uuid import uuid4

from django.db import connection
from django.test import LiveServerTestCase, override_settings
from django.urls import reverse

from apps.cms.models import CMSPage
from apps.mcp_server.tests.dedicated_tools.pages.base import PageCallsMixin
from apps.mcp_server.tests.dedicated_tools.pages.loopback import connect
from apps.mcp_server.tests.oauth.support import patch_fetch

from .races import RollbackRaceMixin


@skipUnless(connection.vendor == "postgresql", "requires independent PostgreSQL transactions")
@override_settings(ADMIN_REQUIRE_CONFIRMATION=True, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False)
class RollbackHttpTests(RollbackRaceMixin, PageCallsMixin, LiveServerTestCase):
    host = "127.0.0.1"

    def setUp(self):
        super().setUp()
        self.enterContext(override_settings(BACKEND_URL=self.live_server_url))
        self.enterContext(patch_fetch())
        self.reader, _ = connect(self, "read")
        self.writer, self.editor = connect(self, "write")
        self.full, self.reviewer = connect(self, "full")

    def draft(self, slug, block_type, data, **fields):
        arguments = {
            "slug": slug,
            "route": "/" + slug,
            "title": slug,
            "blocks": [{"block_type": block_type, "data": data}],
            **fields,
        }
        proposal = self.ok(self.writer, "cms_create_page", **arguments)
        self.assertFalse(CMSPage.objects.filter(slug=slug).exists())
        self.editor.approve(proposal)
        result = self.ok(self.writer, "cms_create_page", **arguments)
        return CMSPage.objects.get(pk=result["page"]["id"]), result

    def approve_merge(self, arguments):
        self.reviewer.approve(self.ok(self.full, "execute_admin_operation", **arguments))

    def rollback(self, call):
        url = reverse("admin:mcp_server_mcpcalllog_roll_back_call", args=[call.pk])
        self.editor.get(url)
        response = self.editor.submit(url)
        notices = []
        if response.status_code == 302:
            text = self.editor.get(response.headers["Location"]).stripped_strings
            notices = [message for message in text if message.startswith(("Not rolled back", "Rolled back cms_"))]
        return response.status_code, notices

    def test_approved_merge_and_rollback_complete_without_a_generic_error(self):
        self.check_merge(detects_first=False)

    def test_browser_rollback_never_returns_500_during_merge(self):
        self.check_merge(detects_first=True)

    def test_schedule_detachment_keeps_the_browser_rollbacks_restored_heading(self):
        self.check_schedule()

    def test_browser_can_undo_a_label_without_reintroducing_any_sponsor(self):
        from apps.mcp_server.models import McpCallLog

        missing = str(uuid4())
        page, created = self.draft("legacy-wall", "sponsor_custom_wall", {"sponsor_ids": [missing]})
        self.assertIn("no sponsor has this id", str(created["warnings"]))
        before = self.read(page)
        self.ok(
            self.writer,
            "cms_update_block",
            slug=page.slug,
            block_id=before["blocks"][0]["id"],
            admin_label="New label",
            expected_updated_at=before["updated_at"],
        )
        call = McpCallLog.objects.get(tool="cms_update_block")
        status, notices = self.rollback(call)
        self.assertEqual(status, 302)
        self.assertTrue(any(m.startswith("Rolled back cms_update_block") for m in notices), notices)
        call.refresh_from_db()
        self.assertIsNotNone(call.rolled_back_at)
        self.assertEqual(self.read(page)["blocks"], before["blocks"])
        self.assertEqual(page.blocks.get().data["sponsor_ids"], [missing])
        self.assertEqual(page.blocks.get().admin_label, "")
