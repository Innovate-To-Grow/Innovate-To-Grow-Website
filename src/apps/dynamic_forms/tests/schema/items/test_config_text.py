from django.test import SimpleTestCase

from apps.dynamic_forms.tests.schema.support.factories import SchemaAssertions, question


class TextConfigTests(SchemaAssertions, SimpleTestCase):
    def test_short_text_config(self):
        item = self.assertValid(question(config={"min_length": "2", "max_length": 40.0, "pattern": "letters"}))
        self.assertEqual(item["config"], {"min_length": 2, "max_length": 40, "pattern": "letters"})
        for pattern in ("digits", "alphanumeric", "no_spaces", None, ""):
            with self.subTest(pattern=pattern):
                self.assertValid(question(config={"pattern": pattern}))

    def test_short_text_rejects_custom_regex_and_bad_bounds(self):
        self.assertItemError(
            question(config={"pattern": "^[a-z]+$"}), "Allowed characters: Choose one of the listed values."
        )
        self.assertItemError(
            question(config={"max_length": 501}), "Maximum length must be a whole number between 1 and 500."
        )
        self.assertItemError(question(config={"max_length": 0}), "between 1 and 500")
        self.assertItemError(
            question(config={"min_length": -1}), "Minimum length must be a whole number between 0 and 500."
        )
        self.assertItemError(question(config={"min_length": True}), "Minimum length must be a whole number")
        self.assertItemError(question(config={"min_length": 2.5}), "Minimum length must be a whole number")
        self.assertItemError(
            question(config={"min_length": 50, "max_length": 10}),
            "Minimum length cannot be greater than maximum length.",
        )

    def test_paragraph_config(self):
        item = self.assertValid(question("paragraph", config={"min_length": 10}))
        self.assertEqual(item["config"], {"min_length": 10, "max_length": 5000})
        self.assertValid(question("paragraph", config={"max_length": 10000}))
        self.assertItemError(question("paragraph", config={"max_length": 10001}), "between 1 and 10000")

    def test_name_like_fields(self):
        expected = {"first_name": 150, "middle_name": 150, "last_name": 150, "organization": 255, "job_title": 255}
        for type_, default in expected.items():
            with self.subTest(type=type_):
                self.assertEqual(self.assertValid(question(type_))["config"], {"max_length": default})
                self.assertItemError(question(type_, config={"max_length": 256}), "between 1 and 255")
                self.assertItemError(question(type_, config={"min_length": 1}), 'Unknown setting "min_length"')

    def test_full_name_config(self):
        self.assertEqual(
            self.assertValid(question("full_name"))["config"], {"show_middle": True, "require_middle": False}
        )
        self.assertValid(question("full_name", config={"show_middle": True, "require_middle": True}))
        self.assertItemError(
            question("full_name", config={"show_middle": False, "require_middle": True}),
            "A required middle name must also be shown.",
        )
        self.assertItemError(
            question("full_name", config={"show_middle": "no"}), "Ask for a middle name must be true or false."
        )

    def test_email_allowed_domains_are_normalized(self):
        item = self.assertValid(
            question("email", config={"allowed_domains": [" @UCMerced.edu ", "ucmerced.edu", "", "cs.example.org."]})
        )
        self.assertEqual(item["config"], {"allowed_domains": ["ucmerced.edu", "cs.example.org"]})
        self.assertEqual(self.assertValid(question("email"))["config"], {"allowed_domains": []})

    def test_email_allowed_domains_are_validated(self):
        self.assertItemError(question("email", config={"allowed_domains": "ucmerced.edu"}), "must be a list of domains")
        self.assertItemError(question("email", config={"allowed_domains": [5]}), "must be a list of domains")
        for bad in ("ucmerced", "*.edu", "uc merced.edu", "-a.edu", "a..edu", "<b>.edu"):
            with self.subTest(domain=bad):
                self.assertItemError(
                    question("email", config={"allowed_domains": [bad]}), "is not a valid email domain"
                )
        too_many = [f"d{index}.edu" for index in range(21)]
        self.assertItemError(question("email", config={"allowed_domains": too_many}), "Use at most 20 email domains.")

    def test_phone_and_url_take_no_config(self):
        for type_ in ("phone", "url"):
            with self.subTest(type=type_):
                self.assertEqual(self.assertValid(question(type_, config=None))["config"], {})
                self.assertItemError(question(type_, config={"region": "44"}), 'Unknown setting "region"')

    def test_config_must_be_an_object(self):
        self.assertEqual(self.item_errors(question(config=["max_length"])), ["Field settings must be an object."])
