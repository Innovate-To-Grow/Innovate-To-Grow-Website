"""Compatibility checks for the separate inbound email HTML policy."""

from django.test import SimpleTestCase

from ...services.ingest.reading.sanitize import sanitize_html


class InboundHtmlAllowlistTests(SimpleTestCase):
    def test_contact_links_survive_without_creating_new_links(self):
        html = (
            '<p>staff@example.org <a href="mailto:office@example.org">Email</a> '
            '<a href="tel:+12095550123">Phone</a></p>'
        )
        cleaned, cut = sanitize_html(html, max_chars=1000)
        self.assertFalse(cut)
        self.assertHTMLEqual(cleaned, html.replace("<a ", '<a target="_blank" rel="noopener noreferrer" '))
        self.assertEqual(sanitize_html(cleaned, max_chars=1000), (cleaned, False))

    def test_style_filter_preserves_layout_and_drops_remote_backgrounds(self):
        html = (
            '<p style="margin-left: 10px; color: #456; background: url(https://tracker.example); '
            'position: fixed">Message</p>'
        )
        cleaned, _ = sanitize_html(html, max_chars=1000)
        self.assertRegex(cleaned, r"margin-left:\s*10px")
        self.assertRegex(cleaned, r"color:\s*#456")
        for denied in ("background", "tracker.example", "position"):
            self.assertNotIn(denied, cleaned)
