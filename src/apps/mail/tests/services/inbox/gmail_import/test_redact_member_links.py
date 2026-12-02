"""Importing a copy of a sent campaign must not carry its recipient's personal unsubscribe link."""

from django.test import SimpleTestCase

from apps.mail.services.campaign.gmail_import.messages import redact_login_link_urls

TOKEN = "Mw:1abcDEF:xyz-123_"


class RedactMemberLinksTests(SimpleTestCase):
    def test_unsubscribe_and_resubscribe_urls_are_removed(self):
        for kind in ("unsubscribe", "resubscribe"):
            url = f"https://api.example.edu/mail/{kind}/{TOKEN}/"
            html = f'<p>Hi</p><a href="{url}">Unsubscribe</a> or copy {url}'
            result = redact_login_link_urls(html)
            self.assertNotIn(TOKEN, result)
            self.assertIn('href="#"', result)

    def test_other_links_stay(self):
        html = '<a href="https://example.org/mail/about/">About</a>'
        self.assertEqual(redact_login_link_urls(html), html)
