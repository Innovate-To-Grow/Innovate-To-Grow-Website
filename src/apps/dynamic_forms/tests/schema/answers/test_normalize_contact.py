from django.test import SimpleTestCase

from apps.dynamic_forms.services.schema import email_domain_allowed
from apps.dynamic_forms.tests.schema.support.factories import AnswerAssertions, normalized


class EmailAnswerTests(AnswerAssertions, SimpleTestCase):
    def test_email_is_lowercased_and_trimmed(self):
        item = normalized("email")
        self.assertEqual(self.value(item, "  Ada.Lovelace@Example.EDU "), "ada.lovelace@example.edu")
        self.assertIsNone(self.value(item, " "))

    def test_invalid_email(self):
        item = normalized("email")
        for raw in ("not-an-email", "a@b", "a@@b.edu", "a b@c.edu", "x" * 250 + "@b.edu"):
            with self.subTest(raw=raw):
                self.assertEqual(self.messages(item, raw), ["Enter a valid email address."])
        self.assertEqual(self.messages(item, ["a@b.edu"]), ["Enter an email address."])
        self.assertEqual(self.messages(item, {"value": "a@b.edu"}), ["Enter an email address."])

    def test_allowed_domains_match_the_domain_or_subdomains(self):
        item = normalized("email", config={"allowed_domains": ["ucmerced.edu", "example.org"]})
        self.assertEqual(self.value(item, "a@ucmerced.edu"), "a@ucmerced.edu")
        self.assertEqual(self.value(item, "a@cs.UCMerced.edu"), "a@cs.ucmerced.edu")
        self.assertEqual(self.value(item, "a@example.org"), "a@example.org")
        message = ["Use an email address ending in @ucmerced.edu, @example.org."]
        for raw in ("a@notucmerced.edu", "a@ucmerced.edu.evil.com", "a@gmail.com"):
            with self.subTest(raw=raw):
                self.assertEqual(self.messages(item, raw), message)

    def test_domain_helper(self):
        self.assertTrue(email_domain_allowed("a@x.com", []))
        self.assertTrue(email_domain_allowed("a@Sub.X.com", ["x.com"]))
        self.assertFalse(email_domain_allowed("a@yx.com", ["x.com"]))

    def test_custom_error_message(self):
        item = normalized("email", error_message="Use your campus email.")
        self.assertEqual(self.messages(item, "nope"), ["Use your campus email."])


class PhoneAnswerTests(AnswerAssertions, SimpleTestCase):
    def test_us_numbers_become_ten_national_digits(self):
        item = normalized("phone")
        for raw in ("(209) 555-0100", "+12095550100", "1 209 555 0100", "209.555.0100"):
            with self.subTest(raw=raw):
                self.assertEqual(self.value(item, raw), "2095550100")
        self.assertIsNone(self.value(item, "  "))

    def test_invalid_numbers(self):
        item = normalized("phone")
        self.assertEqual(self.messages(item, "+44 20 7946 0958"), ["Enter a 10-digit US phone number."])
        self.assertEqual(self.messages(item, "209-555-01OO"), ["Enter a US phone number using digits only."])
        self.assertEqual(self.messages(item, 2095550100), ["Enter a phone number."])


class UrlAnswerTests(AnswerAssertions, SimpleTestCase):
    def test_http_and_https_urls(self):
        item = normalized("url")
        self.assertEqual(self.value(item, " https://example.com/a?b=1 "), "https://example.com/a?b=1")
        self.assertEqual(self.value(item, "http://example.com"), "http://example.com")
        self.assertEqual(self.value(item, "example.com/page"), "https://example.com/page")
        self.assertEqual(self.value(item, "example.com:8080/x"), "https://example.com:8080/x")
        self.assertIsNone(self.value(item, ""))

    def test_other_schemes_and_malformed_urls_are_rejected(self):
        item = normalized("url")
        message = ["Enter a valid web address starting with http:// or https://."]
        for raw in (
            "javascript:alert(1)",
            "ftp://example.com",
            "mailto:a@b.edu",
            "https://",
            "http://exa mple.com",
            "not a url",
        ):
            with self.subTest(raw=raw):
                self.assertEqual(self.messages(item, raw), message)
        self.assertEqual(self.messages(item, 5), ["Enter a web address."])

    def test_length_limit(self):
        item = normalized("url")
        self.assertEqual(
            self.messages(item, "https://example.com/" + "a" * 1990), ["Use a web address of at most 2000 characters."]
        )
