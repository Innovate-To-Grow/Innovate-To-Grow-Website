"""Review regressions: id anchoring, config parsing, required config keys, default text and link safety."""

from django.test import SimpleTestCase

from apps.dynamic_forms.services.schema import SchemaError, builder_metadata, validate_settings
from apps.dynamic_forms.services.schema.common.plain_text import MARKUP_MESSAGE, SCRIPT_LINK_MESSAGE
from apps.dynamic_forms.tests.schema.support.factories import SchemaAssertions, question


class IdAnchoringTests(SchemaAssertions, SimpleTestCase):
    def test_item_ids_with_a_trailing_newline_are_rejected(self):
        for bad_id in ("q_abc\n", "q_abc\r\n", "\nq_abc", "q_ab\u0661"):
            with self.subTest(item_id=repr(bad_id)):
                errors = self.schema_errors([question(item_id=bad_id)])
                self.assertIn("Item 1 has an invalid id", errors["__all__"][0])

    def test_option_ids_with_a_trailing_newline_are_rejected(self):
        for bad_id in ("opt_a\n", "a\n", "\u0661"):
            with self.subTest(option_id=repr(bad_id)):
                item = question("single_choice", config={"options": [{"id": bad_id, "label": "A"}]})
                self.assertItemError(item, "Option ids must be 1-40 lowercase letters, digits or underscores.")

    def test_javascript_internal_names_are_reserved(self):
        errors = self.schema_errors([question(item_id="constructor"), question(item_id="prototype")])
        self.assertEqual(
            errors["__all__"],
            [
                'Item 1 uses the reserved id "constructor"; choose another id.',
                'Item 2 uses the reserved id "prototype"; choose another id.',
            ],
        )
        for option_id in ("__proto__", "constructor"):
            with self.subTest(option_id=option_id):
                item = question("dropdown", config={"options": [{"id": option_id, "label": "A"}]})
                self.assertItemError(item, f'The option id "{option_id}" is reserved; choose another id.')
        self.assertEqual(builder_metadata()["reserved_ids"], ["__proto__", "constructor", "prototype"])


class ConfigParsingTests(SchemaAssertions, SimpleTestCase):
    def test_malformed_integer_strings_are_errors_not_crashes(self):
        for raw in ("--5", "-", "+-5", "\u00b2", "\uff15", "5.0.0", "1" * 30):
            with self.subTest(raw=raw):
                self.assertItemError(
                    question(config={"max_length": raw}), "Maximum length must be a whole number between 1 and 500."
                )

    def test_signed_integer_strings_are_accepted(self):
        item = self.assertValid(question(config={"min_length": " +2 ", "max_length": "40"}))
        self.assertEqual((item["config"]["min_length"], item["config"]["max_length"]), (2, 40))

    def test_blank_required_config_keys_are_errors(self):
        for type_ in ("single_choice", "dropdown", "checkboxes"):
            for blank in ("", "   "):
                with self.subTest(type=type_, blank=repr(blank)):
                    self.assertEqual(
                        self.item_errors(question(type_, required=True, config={"options": blank})),
                        ["Options is required."],
                    )


class DefaultTextTests(SchemaAssertions, SimpleTestCase):
    def test_text_defaults_must_be_plain_text(self):
        cases = (
            ("short_text", "<b>Hi</b>", MARKUP_MESSAGE),
            ("paragraph", "Line\n<script>x</script>", MARKUP_MESSAGE),
            ("short_text", "javascript:alert(1)", SCRIPT_LINK_MESSAGE),
            ("short_text", "a\u202eb", "Remove control characters from this text."),
        )
        for type_, default, message in cases:
            with self.subTest(default=default):
                self.assertEqual(self.item_errors(question(type_, default=default)), [f"Default answer: {message}"])

    def test_literal_comparisons_stay_valid_defaults(self):
        self.assertEqual(self.assertValid(question(default="Budget < 5k"))["default"], "Budget < 5k")


class LinkCredentialTests(SchemaAssertions, SimpleTestCase):
    def test_consent_links_with_credentials_are_rejected(self):
        for link in ("https://trusted.example@evil.example/terms", "http://user:pass@example.com/"):
            with self.subTest(link=link):
                item = question("consent", config={"statement": "I agree.", "link_url": link})
                self.assertItemError(item, "Link URL must not contain a user name or password.")

    def test_redirects_with_credentials_are_rejected(self):
        settings = {"confirmation": {"type": "redirect", "redirect_url": "https://ucmerced.edu@evil.example/"}}
        with self.assertRaises(SchemaError) as ctx:
            validate_settings(settings, items=[], access_mode="public")
        self.assertEqual(
            ctx.exception.errors, {"confirmation": ["Redirect URL must not contain a user name or password."]}
        )
        ok = {"confirmation": {"type": "redirect", "redirect_url": "https://example.com/thanks?from=@form"}}
        normalized = validate_settings(ok, items=[], access_mode="public")
        self.assertEqual(normalized["confirmation"]["redirect_url"], "https://example.com/thanks?from=@form")


class MetadataIsolationTests(SimpleTestCase):
    def test_mutating_metadata_does_not_change_the_registry(self):
        def number_checks():
            entry = next(field for field in builder_metadata()["field_types"] if field["type"] == "number")
            return entry["checks"]

        number_checks()[1]["keys"].append("tampered")
        number_checks()[0]["message"] = "tampered"
        self.assertEqual(number_checks()[1]["keys"], ["min", "max"])
        self.assertNotEqual(number_checks()[0]["message"], "tampered")
