"""A real OAuth approval races a typed Admin confirmation and an MCP copy on separate HTTP connections."""

import threading
from unittest import skipUnless

from django.db import connection, transaction
from django.db.models.signals import post_init
from django.test import LiveServerTestCase, override_settings
from django.urls import reverse

from apps.cms.models import CMSBlock, CMSPage, SponsorYear
from apps.cms.tests.admin.page_save.helpers import page_form_data
from apps.mcp_server.tests.oauth.support import patch_fetch

from .base import PageCallsMixin, sponsor_pair
from .locks import pending_call, wait_for_db_lock
from .loopback import Loopback, connect


@skipUnless(connection.vendor == "postgresql", "requires independent PostgreSQL transactions")
@override_settings(ADMIN_REQUIRE_CONFIRMATION=True, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False)
class MergeHttpTests(PageCallsMixin, LiveServerTestCase):
    host = "127.0.0.1"

    def setUp(self):
        super().setUp()
        self.enterContext(override_settings(BACKEND_URL=self.live_server_url))
        self.enterContext(patch_fetch())
        self.reader, _ = connect(self, "read")
        self.writer, self.editor = connect(self, "write")
        self.full, self.reviewer = connect(self, "full")
        self.target, self.source, self.merge = sponsor_pair()
        self.wall = {"block_type": "sponsor_custom_wall", "data": {"sponsor_ids": [self.source]}}

    def approved_draft(self, slug):
        blocks = [{"block_type": "rich_text", "data": {"body_html": "<p>DRAFT-ONLY</p>"}}]
        args = {"slug": slug, "route": "/" + slug, "title": slug, "blocks": blocks}
        proposal = self.ok(self.writer, "cms_create_page", **args)
        self.assertEqual(proposal["status"], "approval_required")
        self.assertFalse(CMSPage.objects.filter(slug=slug).exists())
        self.editor.approve(proposal)
        saved = self.ok(self.writer, "cms_create_page", **args)
        return CMSPage.objects.get(pk=saved["page"]["id"])

    def test_merge_starts_after_admin_opens_the_publish_confirmation(self):
        page = self.approved_draft("protected-release")
        before = self.read(page)
        self.reviewer.approve(self.ok(self.full, "execute_admin_operation", **self.merge))
        guest = Loopback(self)
        path = "/cms/pages/protected-release/"
        self.assertEqual(guest.request("GET", path).status_code, 404)

        url = reverse("admin:cms_cmspage_change", args=[page.pk])
        self.editor.get(url)
        blocks = [{"block_type": "rich_text", "data": {"body_html": "<p>APPROVED</p>"}}, self.wall]
        data = page_form_data(page, blocks, status="published", title="Approved release")
        reply = self.editor.submit(url, **data)
        self.assertEqual(reply.status_code, 302)
        confirm = reply.headers["Location"]
        self.assertIn("confirm-change", confirm)
        screen = self.editor.get(confirm)
        token = screen.select_one('input[name="token"]')["value"]
        word = screen.select_one('label[for="confirm-input"] strong').get_text().strip('"')

        with pending_call() as submit:
            with transaction.atomic():
                SponsorYear.objects.select_for_update().get(sponsor_id=self.source)
                applied = submit(lambda: self.full.call_json("execute_admin_operation", self.merge))
                wait_for_db_lock(applied)
                reply = self.editor.submit(confirm, token=token, confirmation_word=word)
                self.assertEqual(reply.status_code, 302)
                self.assertEqual(reply.headers["Location"], url)
                editor = self.editor.get(url).get_text()
                self.assertIn("Sponsors are being merged", editor)
                self.assertNotIn("was changed successfully", editor)
                self.assertEqual(guest.request("GET", path).status_code, 404)
            result, refused = applied.result(timeout=15)
        self.assertFalse(refused, result)
        self.assertEqual(result["merged"], 1)
        self.assertEqual(guest.request("GET", path).status_code, 404)
        self.assertEqual(self.read(page), before)
        page.refresh_from_db()
        self.assertEqual(page.status, "draft")
        self.assertEqual(page.blocks.get().data["body_html"], "<p>DRAFT-ONLY</p>")

    def test_merge_committed_during_source_read_refuses_the_stale_copy(self):
        page = self.approved_draft("partners")
        self.ok(self.writer, "cms_insert_block", slug=page.slug, block=self.wall)
        self.reviewer.approve(self.ok(self.full, "execute_admin_operation", **self.merge))
        loaded, resume = threading.Event(), threading.Event()

        def pause_after_query(sender, instance, **kwargs):
            # PostgreSQL has already read both rows. Pause only the first row of this copy.
            if (
                not loaded.is_set()
                and instance.__dict__.get("page_id") == page.pk
                and instance.__dict__.get("block_type") == "rich_text"
            ):
                loaded.set()
                if not resume.wait(timeout=12):
                    raise TimeoutError("Expected the concurrent merge")

        post_init.connect(pause_after_query, sender=CMSBlock)
        try:
            with pending_call() as submit:
                copy = submit(lambda: self.writer.call_json("cms_duplicate_page", {"slug": page.slug}))
                try:
                    self.assertTrue(loaded.wait(timeout=8))
                    self.assertEqual(self.ok(self.full, "execute_admin_operation", **self.merge)["merged"], 1)
                finally:
                    resume.set()
                result, refused = copy.result(timeout=12)
        finally:
            post_init.disconnect(pause_after_query, sender=CMSBlock)
        self.assertTrue(refused, result)
        self.assertIn("sponsor no longer exists", result)
        self.assertFalse(CMSPage.objects.filter(slug="partners-copy").exists())
        self.check_wall(page, self.target)
        self.ok(self.writer, "cms_duplicate_page", slug=page.slug)
        self.check_wall(CMSPage.objects.get(slug="partners-copy"), self.target)
