"""Embed URLs that urllib and a browser's WHATWG parser read differently are rejected, not interpreted."""

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.cms.models import CMSBlock, CMSEmbedAllowedHost, CMSPage
from apps.cms.services.sanitization.embed_hosts import InvalidEmbedURL, invalidate_cache, parse_embed_url
from apps.cms.services.sanitization.sanitize import sanitize_html

# urllib takes the host after "\@" (docs.google.com); a browser reads "\" as "/" and loads evil.example.
BACKSLASH_USERINFO = "https://evil.example\\@docs.google.com/form"
# urllib's host ends with ".youtube.com" (matches *.youtube.com); a browser loads evil.example.
BACKSLASH_WILDCARD = "https://evil.example\\.youtube.com/watch"


class AmbiguousEmbedURLTests(TestCase):
    def test_rejects_backslashes(self):
        for src in (BACKSLASH_USERINFO, BACKSLASH_WILDCARD, "https:\\\\docs.google.com/x"):
            with self.subTest(src=src), self.assertRaises(InvalidEmbedURL):
                parse_embed_url(src)

    def test_rejects_credentials_before_the_host(self):
        for src in (
            "https://user@docs.google.com/form",
            "https://user:secret@docs.google.com/form",
            "https://docs.google.com:443@evil.example/form",
        ):
            with self.subTest(src=src), self.assertRaises(InvalidEmbedURL):
                parse_embed_url(src)

    def test_rejects_control_characters_inside_the_url(self):
        for src in (
            "https://evil.example\t.youtube.com/",
            "https://docs.google.com/\nform",
            "https://a\x00.youtube.com/",
        ):
            with self.subTest(src=src), self.assertRaises(InvalidEmbedURL):
                parse_embed_url(src)

    def test_rejects_hosts_that_are_not_plain_domain_names(self):
        for src in (
            "https://evil.example%2f.youtube.com/",
            "https://evil.example .youtube.com/",
            "https://evil.example．.youtube.com/",
            "https://[docs.google.com/",
        ):
            with self.subTest(src=src), self.assertRaises(InvalidEmbedURL):
                parse_embed_url(src)

    def test_rejects_invalid_ports(self):
        for src in ("https://docs.google.com:abc/form", "https://docs.google.com:70000/form"):
            with self.subTest(src=src), self.assertRaises(InvalidEmbedURL):
                parse_embed_url(src)

    def test_ordinary_embed_urls_still_parse(self):
        for src, host in (
            ("https://docs.google.com/forms/d/e/abc/viewform?embedded=true", "docs.google.com"),
            ("  https://www.youtube.com/embed/abc?start=10#t  ", "www.youtube.com"),
            ("https://video.example.org:8443/embed/1", "video.example.org"),
            ("https://xn--bcher-kva.example/embed", "xn--bcher-kva.example"),
            ("https://docs.google.com/form?next=a@b", "docs.google.com"),
        ):
            with self.subTest(src=src):
                self.assertEqual(parse_embed_url(src), ("https", host))


class AmbiguousEmbedBlockTests(TestCase):
    def setUp(self):
        cache.clear()
        for hostname in ("docs.google.com", "*.youtube.com"):
            CMSEmbedAllowedHost.objects.update_or_create(hostname=hostname, defaults={"is_active": True})
        invalidate_cache()
        self.page = CMSPage.objects.create(slug="embeds", route="/embeds", title="Embeds", status="published")

    def tearDown(self):
        invalidate_cache()

    def _block(self, src):
        return CMSBlock(page=self.page, block_type="embed", sort_order=0, data={"src": src})

    def test_embed_block_with_backslash_url_is_invalid(self):
        for src in (BACKSLASH_USERINFO, BACKSLASH_WILDCARD):
            with self.subTest(src=src), self.assertRaises(ValidationError):
                self._block(src).full_clean()

    def test_embed_block_on_an_allowed_host_is_still_valid(self):
        self._block("https://docs.google.com/form").full_clean()
        self._block("https://www.youtube.com/embed/abc").full_clean()

    def test_rich_text_iframe_with_backslash_url_loses_its_src(self):
        cleaned = sanitize_html(f'<iframe src="{BACKSLASH_USERINFO}"></iframe>')
        self.assertNotIn("evil.example", cleaned)
        kept = sanitize_html('<iframe src="https://docs.google.com/form"></iframe>')
        self.assertIn('src="https://docs.google.com/form"', kept)
