"""A merge may race with an Admin publish or an MCP copy, including before a new wall is visible."""

from unittest import skipUnless

from django.contrib.admin.models import LogEntry
from django.contrib.messages import get_messages
from django.db import connection, transaction
from django.test import Client, TransactionTestCase, override_settings
from django.urls import reverse

from apps.cms.models import CMSPage, RouteRedirect, Sponsor, SponsorYear
from apps.cms.tests.admin.page_save.helpers import page_form_data
from apps.mcp_server.tests.helpers import decide, make_admin

from .base import PageClientsMixin, sponsor_pair
from .locks import pending_call, wait_for_db_lock


@skipUnless(connection.vendor == "postgresql", "requires PostgreSQL locks and read committed isolation")
class SponsorMergeSaveTests(PageClientsMixin, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.target, self.source, self.merge = sponsor_pair()
        self.wall = {"block_type": "sponsor_custom_wall", "data": {"sponsor_ids": [self.source]}}

    def approve(self):
        decide(self.ok(self.full, "execute_admin_operation", **self.merge), self.admin)

    def submit_page(self, page, confirm, *, rename=False):
        url = reverse("admin:cms_cmspage_change", args=[page.pk])
        blocks = [{"block_type": "rich_text", "data": {"body_html": "<p>APPROVED</p>"}}, self.wall]
        data = page_form_data(page, blocks, status="published", title="Approved release")
        if rename:
            data.update(route="/release", keep_previous_url_as_redirect="on")
        with override_settings(ADMIN_REQUIRE_CONFIRMATION=confirm):
            response = self.client.post(url, data)
            if confirm:
                self.assertRedirects(
                    response, reverse("admin:cms_cmspage_confirm_change"), fetch_redirect_response=False
                )
                screen = self.client.get(response.url)
                fields = {key: screen.context[key] for key in ("token", "confirmation_word")}
                response = self.client.post(response.url, fields)
        return response, [str(m) for m in get_messages(response.wsgi_request)]

    def test_publish_is_atomic(self):
        self.check_publish(confirm=False)

    def test_confirmed_publish_is_atomic(self):
        self.check_publish(confirm=True)

    def test_a_conflicted_rename_leaves_no_redirect(self):
        self.check_publish(confirm=True, rename=True)

    def check_publish(self, *, confirm, rename=False):
        page, _ = self.draft("unreleased", "rich_text", {"body_html": "<p>DRAFT-ONLY</p>"})
        before = self.read(page)
        history = LogEntry.objects.filter(object_id=str(page.pk))
        entries = history.count()
        self.client.force_login(make_admin("page-admin@example.org"))
        path = "/cms/pages/unreleased/"
        self.assertEqual(Client().get(path).status_code, 404)
        self.approve()
        with pending_call() as submit, pending_call() as save:
            with transaction.atomic():
                # The approved merge takes its wall guard before it waits for this inline year.
                SponsorYear.objects.select_for_update().get(sponsor_id=self.source)
                merge = submit(lambda: self.full.call_json("execute_admin_operation", self.merge))
                wait_for_db_lock(merge)
                response, messages = save(lambda: self.submit_page(page, confirm, rename=rename)).result(timeout=12)
                during = Client().get(path)
            merged, failed = merge.result(timeout=12)
        self.assertFalse(failed, merged)
        self.assertEqual(merged["merged"], 1)
        self.assertEqual(during.status_code, 404)
        self.assertEqual(Client().get(path).status_code, 404)
        self.assertEqual(self.read(page), before)
        page.refresh_from_db()
        self.assertEqual((page.status, page.title, page.route), ("draft", "unreleased", "/unreleased"))
        self.assertIsNone(page.published_at)
        self.assertEqual(page.blocks.get().data["body_html"], "<p>DRAFT-ONLY</p>")
        self.assertFalse(RouteRedirect.objects.filter(source_path=page.route).exists())
        self.assertEqual(history.count(), entries)
        self.assertRedirects(
            response, reverse("admin:cms_cmspage_change", args=[page.pk]), fetch_redirect_response=False
        )
        self.assertIn("Sponsors are being merged", " ".join(messages))
        self.assertNotIn("successfully", " ".join(messages))

        # A corrected submission through the same editor can still publish.
        self.wall["data"]["sponsor_ids"] = [self.target]
        _, messages = self.submit_page(page, confirm)
        self.assertIn("successfully", " ".join(messages))
        self.assertEqual(self.read(page)["blocks"][1]["data"]["sponsor_ids"], [self.target])
        self.assertContains(Client().get(path), "APPROVED")
        self.assertNotContains(Client().get(path), "DRAFT-ONLY")

    def setup_copy(self):
        page, _ = self.draft("partners", "rich_text", {"body_html": "<p>Intro</p>"})
        self.ok(self.writer, "cms_insert_block", slug=page.slug, block=self.wall)
        self.approve()
        return page

    def test_copy_protects_later_picks_before_inserting_its_first_text_block(self):
        page = self.setup_copy()
        with pending_call() as submit:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("LOCK TABLE cms_cmsblock IN SHARE MODE")
                copy = submit(lambda: self.writer.call_json("cms_duplicate_page", {"slug": page.slug}))
                wait_for_db_lock(copy)
                result, refused = self.full.call_json("execute_admin_operation", self.merge)
            saved, error = copy.result(timeout=12)
        self.assertTrue(refused, result)
        self.assertIn("fresh preview", result)
        self.assertFalse(error, saved)
        self.assertTrue(Sponsor.objects.filter(pk=self.source).exists())
        clone = CMSPage.objects.get(slug="partners-copy")
        self.check_wall(clone, self.source)
        self.approve()
        self.assertEqual(self.ok(self.full, "execute_admin_operation", **self.merge)["merged"], 1)
        for original_or_copy in (page, clone):
            self.check_wall(original_or_copy, self.target)
