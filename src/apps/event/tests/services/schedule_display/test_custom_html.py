"""Custom HTML blocks: the normalizer every reader uses, the sanitizer on the way out, and the admin's notes."""

from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase

from apps.event.services.schedule_display import (
    CUSTOM_HTML_EXAMPLE,
    CUSTOM_HTML_POSITIONS,
    compact_winners_display,
    normalize_winners_display,
    published_winners_display,
)
from apps.event.services.schedule_display.custom_html import (
    _Markup,
    custom_html_notes,
    normalize_custom_html,
    publish_custom_html,
    removed_markup,
    sanitize_custom_html,
)


def block(html="<p>Thank you!</p>", position="end_of_section", **fields):
    return {"id": fields.pop("id", "b1"), "position": position, "html": html, "enabled": True, **fields}


class NormalizeCustomHtmlTest(SimpleTestCase):
    def test_valid_blocks_are_kept_in_list_order(self):
        blocks = [block(id=f"b{index}", position=position) for index, position in enumerate(CUSTOM_HTML_POSITIONS)]

        self.assertEqual(normalize_custom_html(blocks), blocks)
        self.assertEqual(
            list(CUSTOM_HTML_POSITIONS),
            [
                "before_heading",
                "after_heading",
                "after_grand_awards",
                "between_grand_and_tracks",
                "after_track_winners",
                "end_of_section",
            ],
        )

    def test_missing_or_junk_gives_no_blocks(self):
        for raw in (None, {}, "html", 3, {"position": "end_of_section", "html": "<p>x</p>"}):
            with self.subTest(raw=raw):
                self.assertEqual(normalize_custom_html(raw), [])

    def test_invalid_entries_are_dropped_silently(self):
        raw = [
            "junk",
            block(id="unknown", position="sidebar"),
            block(id="no-position", position=None),
            block(id="not-text", html=["<p>x</p>"]),
            {"id": "no-html", "position": "end_of_section"},
            block(id="kept"),
        ]

        self.assertEqual([item["id"] for item in normalize_custom_html(raw)], ["kept"])

    def test_a_block_is_on_when_enabled_is_missing_or_true_and_off_otherwise(self):
        raw = [block(id=str(value), enabled=value) for value in (True, False, "false", 0, "true", None)]
        raw.append({"position": "after_heading", "html": ""})

        enabled = [item["enabled"] for item in normalize_custom_html(raw)]

        self.assertEqual(enabled, [True, False, False, False, False, True, True])

    def test_html_keeps_its_comments_gets_newline_line_breaks_and_is_cut_to_20000(self):
        typed = "<!-- note -->\r\n<p>One</p>\r<p>Two</p>"

        self.assertEqual(normalize_custom_html([block(html=typed)])[0]["html"], "<!-- note -->\n<p>One</p>\n<p>Two</p>")
        long = normalize_custom_html([block(html="x" * 20_050)])[0]["html"]
        self.assertEqual(len(long), 20_000)

    def test_at_most_ten_blocks(self):
        raw = [block(id=f"b{index}") for index in range(12)]

        self.assertEqual([item["id"] for item in normalize_custom_html(raw)], [f"b{index}" for index in range(10)])

    def test_missing_bad_and_repeated_ids_get_the_first_free_number(self):
        raw = [block(id=""), block(id="block-1"), block(id="same"), block(id="same"), block(id="bad id!"), block(id=7)]

        ids = [item["id"] for item in normalize_custom_html(raw)]

        self.assertEqual(ids, ["block-2", "block-1", "same", "block-3", "block-4", "block-5"])
        again = normalize_custom_html(normalize_custom_html(raw))
        self.assertEqual([item["id"] for item in again], ids)

    def test_the_settings_carry_the_blocks_and_store_them_only_when_there_are_some(self):
        blocks = [block(position="after_heading")]
        display = normalize_winners_display({"custom_html": blocks})

        self.assertEqual(display["custom_html"], blocks)
        self.assertEqual(compact_winners_display(display), {"version": 1, "custom_html": blocks})
        self.assertEqual(normalize_winners_display(compact_winners_display(display)), display)
        self.assertEqual(compact_winners_display({"custom_html": []}), {})
        self.assertEqual(normalize_winners_display({})["custom_html"], [])


class SanitizeCustomHtmlTest(TestCase):
    """The CMS's rich-text sanitizer (bleach, apps.cms.services.sanitization), as the custom HTML uses it."""

    def setUp(self):
        cache.clear()

    def test_scripts_handlers_styles_and_javascript_links_are_stripped(self):
        cases = {
            '<p>Hi</p><script>alert("x")</script>': "<script",
            '<p onclick="alert(1)">Hi</p>': "onclick",
            '<img src="https://example.com/a.png" onerror="alert(1)">': "onerror",
            '<a href="javascript:alert(1)">Go</a>': "javascript:",
            '<p style="position:fixed;inset:0">Cover</p>': "style",
            '<object data="x.swf"></object><embed src="x.swf">': "<object",
            '<iframe src="https://not-allowed.example/x"></iframe>': "not-allowed.example",
        }
        for raw, gone in cases.items():
            with self.subTest(raw=raw):
                self.assertNotIn(gone, sanitize_custom_html(raw))

    def test_benign_formatting_is_kept(self):
        html = (
            '<h3 class="itg-well">Thanks</h3><p><strong>Bold</strong> <em>and</em> '
            '<a href="/acknowledgement" target="_blank" rel="noopener">a link</a></p>'
            '<ul><li>One</li></ul><img src="https://example.com/logo.png" alt="Logo" width="120">'
            '<table><tbody><tr><td colspan="2">Cell</td></tr></tbody></table>'
        )

        self.assertEqual(sanitize_custom_html(html), html)

    def test_the_example_passes_unchanged_apart_from_its_comments(self):
        markup = "\n".join(line for line in CUSTOM_HTML_EXAMPLE.splitlines() if not line.startswith("<!--"))

        self.assertEqual(sanitize_custom_html(CUSTOM_HTML_EXAMPLE), markup.strip())
        self.assertEqual(removed_markup(CUSTOM_HTML_EXAMPLE, sanitize_custom_html(CUSTOM_HTML_EXAMPLE)), [])
        self.assertIn('href="/acknowledgement"', CUSTOM_HTML_EXAMPLE)
        self.assertNotIn("&", CUSTOM_HTML_EXAMPLE)

    def test_published_blocks_are_the_switched_on_sanitized_and_not_blank_ones(self):
        blocks = normalize_custom_html(
            [
                block(id="shown", html=' <p onclick="x()">Shown</p> '),
                block(id="off", enabled=False),
                block(id="blank", html="  \n "),
                block(id="comment", html="<!-- only a note -->"),
                block(id="script", html="<script></script>"),
            ]
        )

        self.assertEqual(publish_custom_html(blocks), [block(id="shown", html="<p>Shown</p>")])

    def test_the_public_settings_carry_no_custom_html_without_it(self):
        raw = {"custom_html": [block(html="<p>Secret thanks</p>")]}

        self.assertEqual(published_winners_display(raw, with_custom_html=False)["custom_html"], [])
        self.assertEqual(
            published_winners_display(raw, with_custom_html=True)["custom_html"], [block(html="<p>Secret thanks</p>")]
        )


class CustomHtmlNotesTest(TestCase):
    def setUp(self):
        cache.clear()

    def test_removed_markup_names_each_tag_and_attribute_once(self):
        raw = '<p style="x" onclick="y">A</p><script>z()</script><a href="javascript:z()">B</a><p style="w">C</p>'

        self.assertEqual(removed_markup(raw, sanitize_custom_html(raw)), ["style=", "onclick=", "<script>", "href="])

    def test_markup_the_parser_gives_up_on_gives_no_note_instead_of_an_error(self):
        raw = '<p onclick="x()">A</p><![x[ B'

        self.assertIsInstance(removed_markup(raw, sanitize_custom_html(raw)), list)
        with patch.object(_Markup, "feed", side_effect=AssertionError("unknown status keyword in marked section")):
            self.assertEqual(removed_markup(raw, "<p>A</p>"), [])

    def test_notes_say_what_the_site_leaves_out_and_which_blocks_are_empty(self):
        blocks = normalize_custom_html(
            [
                block(id="a", position="after_heading", html='<p onclick="x()">Hi</p>'),
                block(id="b", html="<!-- just a note -->"),
                block(id="c", html="<script>x()</script>", enabled=False),
            ]
        )

        notes = custom_html_notes(blocks, publish_custom_html(blocks))

        removed = "Custom HTML block 1 (after the heading): the site leaves out onclick=."
        empty = "Custom HTML block 2 (at the end of the winners section) is empty, so it is not shown."
        self.assertEqual(notes, [{"level": "warning", "text": removed}, {"level": "info", "text": empty}])
