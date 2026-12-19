from django.test import SimpleTestCase

from apps.dynamic_forms.services.schema.common.errors import InvalidValue
from apps.dynamic_forms.services.schema.common.plain_text import (
    CONTROL_MESSAGE,
    MARKUP_MESSAGE,
    SCRIPT_LINK_MESSAGE,
    clean_answer_text,
    clean_link,
    clean_redirect,
    clean_text,
)


class CleanTextTests(SimpleTestCase):
    def message(self, func, *args, **kwargs):
        with self.assertRaises(InvalidValue) as ctx:
            func(*args, **kwargs)
        return ctx.exception.message

    def test_plain_text_is_normalized(self):
        self.assertEqual(clean_text(None, max_length=10), "")
        self.assertEqual(clean_text("  a \n b\t c ", max_length=10), "a b c")
        self.assertEqual(clean_text(" line 1\r\nline 2 ", max_length=20, multiline=True), "line 1\nline 2")
        self.assertEqual(clean_text("Budget < 5k & a > b", max_length=40), "Budget < 5k & a > b")

    def test_markup_is_rejected(self):
        for value in ("<b>bold</b>", "x</p>", "<!-- c -->", "<?xml?>", "< script>", "<img src=x onerror=1>"):
            with self.subTest(value=value):
                self.assertEqual(self.message(clean_text, value, max_length=100), MARKUP_MESSAGE)

    def test_script_links_and_control_characters_are_rejected(self):
        self.assertEqual(self.message(clean_text, "see JavaScript :alert(1)", max_length=100), SCRIPT_LINK_MESSAGE)
        for value in ("a\x00b", "a\x1bb", "a\x7fb", "a\u202eb", "a\x85b"):
            with self.subTest(value=repr(value)):
                self.assertEqual(self.message(clean_text, value, max_length=100), CONTROL_MESSAGE)

    def test_type_and_length(self):
        self.assertEqual(self.message(clean_text, 5, max_length=10, label="Title"), "Title must be text.")
        self.assertEqual(
            self.message(clean_text, "abcdef", max_length=5, label="Title"), "Title must be at most 5 characters."
        )

    def test_answer_text_keeps_markup_as_literal_text(self):
        self.assertEqual(clean_answer_text(" <b>hi</b> "), "<b>hi</b>")
        self.assertEqual(clean_answer_text("a\nb\tc"), "a b c")
        self.assertEqual(clean_answer_text("a\r\nb", multiline=True), "a\nb")
        self.assertEqual(self.message(clean_answer_text, 5), "Enter text.")
        self.assertEqual(self.message(clean_answer_text, "a\x00"), CONTROL_MESSAGE)


class LinkTests(SimpleTestCase):
    def message(self, func, *args, **kwargs):
        with self.assertRaises(InvalidValue) as ctx:
            func(*args, **kwargs)
        return ctx.exception.message

    def test_valid_links(self):
        self.assertEqual(clean_link(None, max_length=50), "")
        self.assertEqual(clean_link("  ", max_length=50), "")
        self.assertEqual(clean_link(" /terms ", max_length=50), "/terms")
        self.assertEqual(clean_link("http://example.com/a", max_length=50), "http://example.com/a")
        self.assertEqual(clean_link("https://example.com/a?b=1#c", max_length=50), "https://example.com/a?b=1#c")

    def test_invalid_links(self):
        for value in (
            "//evil.example",
            "/\\evil.example",
            "javascript:alert(1)",
            "ftp://example.com",
            "https:example.com",
            "https://exa mple.com",
            "https://example.com\\@evil",
            "https://example.com/<x>",
            "mailto:a@b.c",
            "example.com",
            "https://a.com/\x00",
        ):
            with self.subTest(value=value), self.assertRaises(InvalidValue):
                clean_link(value, max_length=100)
        self.assertEqual(self.message(clean_link, "JavaScript:alert(1)", max_length=50), SCRIPT_LINK_MESSAGE)
        self.assertEqual(self.message(clean_link, 3, max_length=50, label="Link URL"), "Link URL must be text.")
        self.assertIn("at most 10", self.message(clean_link, "/aaaaaaaaaaaaaa", max_length=10))

    def test_redirects_need_https_or_a_site_path(self):
        self.assertEqual(clean_redirect("/thanks", max_length=50), "/thanks")
        self.assertEqual(clean_redirect("https://example.com/ok", max_length=50), "https://example.com/ok")
        self.assertEqual(clean_redirect("", max_length=50), "")
        self.assertIn("https:// URL", self.message(clean_redirect, "http://example.com/ok", max_length=50))
        self.assertIn("single /", self.message(clean_redirect, "//evil.example", max_length=50))
