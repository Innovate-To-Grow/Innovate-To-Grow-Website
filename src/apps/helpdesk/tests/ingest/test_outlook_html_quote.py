"""An HTML-only answer from Outlook: the original below its reply marker is quote, never the sender's own words."""

from django.test import SimpleTestCase

from ...services.ingest.routing import scam

ORIGINAL = "Your account has been suspended. Reply with your password and bank account number."


class OutlookHtmlQuoteTests(SimpleTestCase):
    def test_everything_after_the_reply_marker_is_dropped(self):
        for marker in ('<div id="appendonsend"></div>', '<div id="divRplyFwdMsg"><b>From:</b> I2G</div>'):
            with self.subTest(marker=marker[:20]):
                html = f"<div>Thanks, the reset worked.</div>{marker}<hr><div>{ORIGINAL}</div><p>{ORIGINAL}</p>"
                own = scam.own_words("", html)
                self.assertEqual(own, "Thanks, the reset worked.")

    def test_without_a_marker_the_whole_answer_is_the_senders(self):
        self.assertIn("password", scam.own_words("", f"<div>{ORIGINAL}</div>"))

    def test_a_plain_text_part_wins_over_the_html(self):
        self.assertEqual(
            scam.own_words("Plain words.", f'<div id="appendonsend"></div><p>{ORIGINAL}</p>'), "Plain words."
        )
