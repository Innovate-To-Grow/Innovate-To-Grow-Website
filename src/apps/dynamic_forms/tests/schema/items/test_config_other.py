from django.test import SimpleTestCase

from apps.dynamic_forms.tests.schema.support.factories import SchemaAssertions, question


class TemporalConfigTests(SchemaAssertions, SimpleTestCase):
    def test_date_limits(self):
        item = self.assertValid(question("date", config={"min_date": " 2026-01-01 ", "max_date": "2026-12-31"}))
        self.assertEqual(item["config"], {"min_date": "2026-01-01", "max_date": "2026-12-31"})
        self.assertItemError(
            question("date", config={"min_date": "2026-13-01"}), "Earliest allowed: Enter a valid date"
        )
        self.assertItemError(
            question("date", config={"min_date": "2027-01-01", "max_date": "2026-01-01"}),
            "The earliest allowed value cannot be after the latest allowed value.",
        )

    def test_time_limits(self):
        item = self.assertValid(question("time", config={"min_time": "09:00", "max_time": ""}))
        self.assertEqual(item["config"], {"min_time": "09:00", "max_time": None})
        self.assertItemError(question("time", config={"max_time": "9am"}), "Latest allowed: Enter a valid time")
        self.assertItemError(question("time", config={"min_time": "17:00", "max_time": "09:00"}), "cannot be after")

    def test_datetime_limits(self):
        item = self.assertValid(question("datetime", config={"min_datetime": "2026-01-01T08:00"}))
        self.assertEqual(item["config"], {"min_datetime": "2026-01-01T08:00", "max_datetime": None})
        self.assertItemError(
            question("datetime", config={"max_datetime": "2026-01-01 08:00"}), "Enter a valid date and time"
        )


class FileUploadConfigTests(SchemaAssertions, SimpleTestCase):
    def test_defaults(self):
        self.assertEqual(
            self.assertValid(question("file_upload"))["config"],
            {"allowed_types": ["pdf", "docx", "png", "jpeg"], "max_files": 1, "max_file_size_mb": 10},
        )

    def test_allowed_types_are_a_canonical_subset(self):
        item = self.assertValid(question("file_upload", config={"allowed_types": ["CSV", ".pdf", "jpg", "pdf", " "]}))
        self.assertEqual(item["config"]["allowed_types"], ["pdf", "jpeg", "csv"])
        self.assertItemError(question("file_upload", config={"allowed_types": ["exe"]}), "Unsupported file type: exe.")
        self.assertItemError(
            question("file_upload", config={"allowed_types": ["svg", "pdf"]}), "Unsupported file type: svg."
        )
        self.assertItemError(question("file_upload", config={"allowed_types": []}), "Allow at least one file type.")
        self.assertItemError(question("file_upload", config={"allowed_types": "pdf"}), "must be a list of file types")

    def test_count_and_size_limits(self):
        self.assertValid(question("file_upload", config={"max_files": 10, "max_file_size_mb": 25}))
        self.assertItemError(question("file_upload", config={"max_files": 11}), "between 1 and 10")
        self.assertItemError(question("file_upload", config={"max_file_size_mb": 26}), "between 1 and 25")
        self.assertItemError(question("file_upload", config={"max_file_size_mb": 0}), "between 1 and 25")


class ConsentConfigTests(SchemaAssertions, SimpleTestCase):
    def test_statement_is_required_plain_text(self):
        self.assertEqual(self.item_errors(question("consent")), ["Statement is required."])
        self.assertEqual(self.item_errors(question("consent", config={"statement": "   "})), ["Statement is required."])
        self.assertItemError(
            question("consent", config={"statement": "<a href=x>terms</a>"}), "HTML is not allowed here"
        )
        self.assertItemError(question("consent", config={"statement": "x" * 2001}), "at most 2000 characters")
        item = self.assertValid(question("consent", config={"statement": " I agree\nto the terms. "}))
        self.assertEqual(item["config"], {"statement": "I agree\nto the terms.", "link_url": "", "link_label": ""})

    def test_link_must_be_safe(self):
        good = {"statement": "I agree.", "link_url": "/terms", "link_label": "Read the terms"}
        self.assertEqual(self.assertValid(question("consent", config=good))["config"]["link_url"], "/terms")
        https = {**good, "link_url": "https://example.com/terms"}
        self.assertEqual(
            self.assertValid(question("consent", config=https))["config"]["link_url"], "https://example.com/terms"
        )
        for bad in ("javascript:alert(1)", "//evil.example", "data:text/html,x", "terms.html"):
            with self.subTest(link=bad):
                self.assertItemError(question("consent", config={**good, "link_url": bad}), "Link URL")

    def test_link_label_needs_a_link(self):
        config = {"statement": "I agree.", "link_label": "Terms"}
        self.assertItemError(question("consent", config=config), "Add a link URL or remove the link text.")
