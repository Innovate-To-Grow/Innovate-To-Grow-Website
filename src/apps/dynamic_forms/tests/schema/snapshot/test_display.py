from django.test import SimpleTestCase, override_settings

from apps.dynamic_forms.services.answers import compute_display, display_value, local_datetime_text, snapshot_answer
from apps.dynamic_forms.tests.schema.support.factories import normalized


def entry(type_, value, **extra):
    return {"id": "q_x", "type": type_, "label": "Q", "value": value, **extra}


class DisplayTests(SimpleTestCase):
    def test_display_per_type(self):
        cases = [
            (entry("short_text", "Hello"), "Hello"),
            (entry("url", "https://example.com"), "https://example.com"),
            (entry("full_name", {"first": "Ada", "middle": "", "last": "Lovelace"}), "Ada Lovelace"),
            (entry("phone", "2095550100"), "(209) 555-0100"),
            (entry("number", 0.00001), "0.00001"),
            (entry("number", 12), "12"),
            (entry("checkboxes", ["a", "b"], labels=["A", "B"]), "A, B"),
            (entry("checkboxes", ["a", "b"]), "a, b"),
            (entry("single_choice", "a", labels=[]), "a"),
            (entry("yes_no", True), "Yes"),
            (entry("yes_no", False), "No"),
            (entry("rating", 4), "4"),
            (entry("linear_scale", 0), "0"),
            (entry("date", "2026-12-18"), "2026-12-18"),
            (entry("time", "09:30"), "09:30"),
            (entry("file_upload", ["u1"], files=[{"name": "A.pdf"}, {"name": "B.pdf"}]), "A.pdf, B.pdf"),
            (entry("file_upload", ["u1"]), "1 file"),
            (entry("file_upload", ["u1", "u2"], files=[]), "2 files"),
            (entry("file_upload", "u1"), "0 files"),
            (entry("consent", True), "Agreed"),
            (entry("consent", False), ""),
            (entry("retired", {"x": 1}), "{'x': 1}"),
            (entry("short_text", None), ""),
        ]
        for snapshot, expected in cases:
            with self.subTest(type=snapshot["type"], value=snapshot["value"]):
                self.assertEqual(compute_display(snapshot), expected)

    def test_rating_display_uses_the_item_scale(self):
        item = normalized("rating", config={"max": 10})
        self.assertEqual(snapshot_answer(item, 7)["display"], "7 of 10")

    def test_datetime_display_names_the_site_timezone(self):
        self.assertEqual(local_datetime_text("2026-12-18T15:00"), "2026-12-18 15:00 PST")
        self.assertEqual(local_datetime_text("2026-07-04T09:30"), "2026-07-04 09:30 PDT")
        self.assertEqual(compute_display(entry("datetime", "2026-07-04T09:30")), "2026-07-04 09:30 PDT")

    @override_settings(TIME_ZONE="UTC")
    def test_datetime_display_follows_the_configured_timezone(self):
        self.assertEqual(local_datetime_text("2026-12-18T15:00"), "2026-12-18 15:00 UTC")

    def test_malformed_values_fall_back_to_text(self):
        self.assertEqual(compute_display(entry("full_name", "Ada")), "Ada")
        self.assertEqual(compute_display(entry("datetime", "not a date")), "not a date")
        self.assertEqual(compute_display(entry("number", "abc")), "abc")

    def test_display_value_prefers_the_stored_display(self):
        self.assertEqual(display_value(entry("short_text", "new", display="stored")), "stored")
        self.assertEqual(display_value(entry("phone", "2095550100")), "(209) 555-0100")
        self.assertEqual(display_value("junk"), "")
