from unittest.mock import patch

from django.test import TestCase

from apps.cms.models import NewsFeedSource
from apps.cms.services.news.feed_parser import fetch_feed
from apps.cms.services.news.scraper import article_image_url, scrape_article
from apps.cms.services.news.sync import sync_news


class ConfiguredSourceTests(TestCase):
    @patch("apps.cms.services.news.feed_parser.safe_urlopen")
    def test_blank_sync_url_uses_the_selected_active_source(self, open_url):
        source = NewsFeedSource.objects.create(name="College", feed_url="https://example.org/rss", source_key="college")
        open_url.return_value.__enter__.return_value.read.return_value = b"<rss><channel /></rss>"
        for url in ("", "   "):
            with self.subTest(url=url):
                open_url.reset_mock()
                sync_news(feed_url=url, source_key=source.source_key)
                self.assertEqual(open_url.call_args.args, (source.feed_url,))
        source.is_active = False
        source.save()
        open_url.reset_mock()
        with self.assertRaisesMessage(ValueError, "No active news feed"):
            fetch_feed("", source_key=source.source_key)
        open_url.assert_not_called()

    @patch("apps.cms.services.news.feed_parser.safe_urlopen")
    def test_direct_sync_uses_only_the_matching_active_source(self, open_url):
        source = NewsFeedSource.objects.create(
            name="Remote", feed_url="https://example.org/current/rss", source_key="remote"
        )
        open_url.return_value.__enter__.return_value.read.return_value = b"feed"
        self.assertEqual(fetch_feed(source_key=source.source_key), b"feed")
        self.assertEqual(open_url.call_args.args, (source.feed_url,))
        source.is_active = False
        source.save()
        with self.assertRaisesMessage(ValueError, "No active news feed"):
            fetch_feed(source_key=source.source_key)
        open_url.assert_called_once()

    @patch("apps.cms.services.news.scraper.safe_urlopen")
    def test_images_resolve_against_redirected_source_not_a_fixed_domain(self, open_url):
        response = open_url.return_value.__enter__.return_value
        response.geturl.return_value = "https://press.example.org/briefs/new/"
        response.read.return_value = b"""
        <meta property="og:image" content="../covers/story.jpg">
        <article itemprop="articleBody">
          <img src="/news/one.jpg"><img src="inline.jpg"><img src="javascript:bad">
        </article>
        """
        result = scrape_article("https://example.org/old")
        self.assertEqual(result["hero_image_url"], "https://press.example.org/briefs/covers/story.jpg")
        self.assertIn('src="https://press.example.org/news/one.jpg"', result["body_html"])
        self.assertIn('src="https://press.example.org/briefs/new/inline.jpg"', result["body_html"])
        self.assertNotIn("javascript", result["body_html"])

    def test_relative_and_invalid_image_references(self):
        for src in ("data:image/png;base64,", "javascript:alert(1)", "https://[", "file:///tmp/image", "", "  "):
            self.assertEqual(article_image_url("https://press.example.com/story", src), "")
        self.assertEqual(
            article_image_url("https://other.example.org/path", "//cdn.example.org/a.jpg"),
            "https://cdn.example.org/a.jpg",
        )
