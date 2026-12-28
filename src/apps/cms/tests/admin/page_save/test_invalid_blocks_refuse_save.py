"""A page save never deletes stored blocks that fail validation: it is refused with the block errors shown."""

import json
from unittest.mock import patch

from django.contrib.messages import get_messages
from django.test import RequestFactory
from django.urls import reverse

from apps.cms.admin.cms.page_admin.editor import save_blocks_from_json
from apps.cms.models import CMSBlock, CMSEmbedAllowedHost, CMSPage, Sponsor
from apps.cms.services.pages.sponsors.wall_locks import SponsorWallConflict
from apps.cms.services.sanitization.embed_hosts import invalidate_cache

from .helpers import PageSaveTestCase, page_form_data, stored_blocks_payload

EMBED_DATA = {"src": "https://video.example.org/embed/abc123", "title": "Keynote", "aspect_ratio": "16:9"}


class _Messages:
    def __init__(self):
        self.errors, self.warnings = [], []

    def error(self, request, message):
        self.errors.append(message)

    def warning(self, request, message):
        self.warnings.append(message)


class InvalidStoredBlockRefusesSaveTests(PageSaveTestCase):
    def setUp(self):
        super().setUp()
        self.host = CMSEmbedAllowedHost.objects.create(hostname="video.example.org", is_active=True)
        self.page = CMSPage.objects.create(slug="video-page", route="/video-page", title="Video", status="draft")
        CMSBlock.objects.create(page=self.page, block_type="rich_text", sort_order=0, data={"body_html": "<p>Hi</p>"})
        CMSBlock.objects.create(
            page=self.page, block_type="embed", sort_order=1, admin_label="Keynote video", data=EMBED_DATA
        )
        # The embed was valid when it was saved; then its host is retired from the allowlist.
        self.host.is_active = False
        self.host.save()
        invalidate_cache()

    def stored(self):
        return list(self.page.blocks.order_by("sort_order").values_list("block_type", "admin_label", "data"))

    def test_unrelated_edit_is_refused_and_keeps_every_stored_block(self):
        before = self.stored()
        data = page_form_data(self.page, stored_blocks_payload(self.page), title="Video (typo fixed)")

        response = self.client.post(self.change_url(self.page), data)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Block #2 (embed): Host &#x27;video.example.org&#x27; is not in the embed")
        self.assertEqual(self.stored(), before)
        self.page.refresh_from_db()
        self.assertEqual(self.page.title, "Video")
        self.assertFalse(any("successfully" in str(m) for m in get_messages(response.wsgi_request)))

    def test_save_goes_through_once_the_invalid_block_is_removed(self):
        blocks = stored_blocks_payload(self.page)[:1]

        response = self.client.post(self.change_url(self.page), page_form_data(self.page, blocks, title="Video 2"))

        self.assertEqual(response.status_code, 302)
        self.assertEqual([row[0] for row in self.stored()], ["rich_text"])

    def test_late_block_conflict_does_not_leave_an_empty_published_page_on_add(self):
        page = CMSPage(slug="new-release", route="/new-release", title="Release", status="published")
        sponsor = Sponsor.objects.create(name="Selected")
        blocks = [{"block_type": "sponsor_custom_wall", "data": {"sponsor_ids": [str(sponsor.pk)]}}]
        url = reverse("admin:cms_cmspage_add")
        conflict = SponsorWallConflict("Sponsors are being merged. Reload the page.")
        with patch("apps.cms.services.pages.blocks.replace.guard_wall_write", side_effect=conflict):
            response = self.client.post(url, page_form_data(page, blocks))
        self.assertRedirects(response, url, fetch_redirect_response=False)
        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertEqual(messages, ["The page was not saved. Sponsors are being merged. Reload the page."])
        self.assertFalse(CMSPage.objects.filter(slug=page.slug).exists())

    def test_save_blocks_from_json_keeps_stored_rows_when_a_block_is_invalid(self):
        before = self.stored()
        request = RequestFactory().post("/", {"blocks_json": json.dumps(stored_blocks_payload(self.page))})
        messages = _Messages()

        save_blocks_from_json(request, self.page, messages)

        self.assertEqual(self.stored(), before)
        self.assertEqual(len(messages.errors), 1)
        self.assertIn("not saved", messages.errors[0])
        self.assertTrue(any("not in the embed allowlist" in warning for warning in messages.warnings))
