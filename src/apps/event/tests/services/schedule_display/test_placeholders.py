"""The synced info the Winners display page offers for custom HTML (its buttons and table), and the examples.

The values mirror what the site fills in (pages/src/routes/events/SchedulePage/winners/winnersPlaceholders.ts): the
payload below is the SPA test's (winnersPlaceholders.test.ts), and so are the expected values. ``{{winner N name}}``
on its own: test_project_name.py.
"""

import re

from django.test import SimpleTestCase

from apps.event.services.schedule_display import (
    CUSTOM_HTML_EXAMPLE,
    CUSTOM_HTML_EXAMPLES,
    normalize_winners_display,
    placeholder_catalogue,
)
from apps.event.services.schedule_display.custom_html import sanitize_custom_html


def track(number, topic, winner=""):
    return {"track_number": number, "topic": topic, "winner": winner}


def section(code, display_order, *tracks):
    return {"code": code, "display_order": display_order, "tracks": list(tracks)}


def payload(raw_display=None, **fields):
    """A winners preview payload: three grand awards; CAP, CSE and CEE in that order (CEE has no winner)."""
    return {
        "event": {"id": "schedule-fall", "name": "2026 Fall I2G Event"},
        "show_winners": True,
        "grand_winners": [
            {"section": "CAP", "winner": "CAP-202: Once Upon a Spine", "award": "TriCal Engineering Award"},
            {"section": "CSE", "winner": "CSE-417: CADalysts", "award": ""},
            {"section": "XYZ", "winner": "XYZ-1: Elsewhere"},
        ],
        "sections": [
            section(
                "CAP",
                0,
                track(1, "Mechanics", "CAP-203: Power Aspire"),
                track(2, "Health"),
                track(3, "Farming", "CAP-208: Boll Busters"),
            ),
            section("CSE", 1, track(5, "Tools", "CSE-420: No Edge Left Behind")),
            section("CEE", 2, track(7, "Water")),
        ],
        "winners_display": normalize_winners_display(raw_display or {}),
        **fields,
    }


def values(groups) -> dict:
    return {entry["token"]: entry["value"] for group in groups for entry in group["entries"]}


SITE_VALUES = {
    "{{event_name}}": "2026 Fall I2G Event",
    "{{heading}}": "Winners!",
    "{{winner 1}}": "CAP-202: Once Upon a Spine",
    "{{winner 1 name}}": "Once Upon a Spine",
    "{{award 1}}": "TriCal Engineering Award",
    "{{winner 2}}": "CSE-417: CADalysts",
    "{{winner 2 name}}": "CADalysts",
    "{{award 2}}": "Software Award",
    "{{winner 3}}": "XYZ-1: Elsewhere",
    "{{winner 3 name}}": "Elsewhere",
    "{{award 3}}": "Grand Award",
    "{{track winner 1}}": "CAP-203: Power Aspire",
    "{{track 1}}": "Track 1",
    "{{track 1 topic}}": "Mechanics",
    "{{track winner 2}}": "CAP-208: Boll Busters",
    "{{track 2}}": "Track 3",
    "{{track 2 topic}}": "Farming",
    "{{track winner 3}}": "CSE-420: No Edge Left Behind",
    "{{track 3}}": "Track 5",
    "{{track 3 topic}}": "Tools",
}


class PlaceholderCatalogueTest(SimpleTestCase):
    def test_values_are_the_ones_the_site_fills_in_in_page_order(self):
        groups = placeholder_catalogue(payload())

        self.assertEqual(list(values(groups).items()), list(SITE_VALUES.items()))

    def test_groups_name_each_award_and_track_winner_with_its_class(self):
        groups = placeholder_catalogue(payload())

        self.assertEqual(
            [(group["kind"], group["title"]) for group in groups],
            [
                ("event", "This event"),
                ("grand", "Grand award 1 (CAP)"),
                ("grand", "Grand award 2 (CSE)"),
                ("grand", "Grand award 3 (XYZ)"),
                ("track", "Track winner 1 (CAP)"),
                ("track", "Track winner 2 (CAP)"),
                ("track", "Track winner 3 (CSE)"),
            ],
        )
        labels = [entry["label"] for entry in groups[1]["entries"]]
        self.assertEqual(labels, ["Winner 1", "Winner 1's project", "Award 1"])
        labels = [entry["label"] for entry in groups[5]["entries"]]
        self.assertEqual(labels, ["Track winner 2", "Track winner 2's track", "Track winner 2's topic"])
        self.assertTrue(all(entry["about"] for group in groups for entry in group["entries"]))

    def test_the_heading_and_a_typed_award_label_follow_the_settings(self):
        edited = payload({"heading": "Champions", "award_labels": {"CSE": "Software Prize"}})

        found = values(placeholder_catalogue(edited))

        self.assertEqual(
            [found["{{heading}}"], found["{{award 1}}"], found["{{award 2}}"]],
            ["Champions", "TriCal Engineering Award", "Software Prize"],
        )

    def test_hidden_parts_keep_their_values(self):
        hidden = payload({"grand": {"show": False}, "tracks": {"show": False}})

        self.assertEqual(values(placeholder_catalogue(hidden)), SITE_VALUES)

    def test_grand_awards_the_section_does_not_list_are_not_counted(self):
        grand = [
            {"section": "", "winner": "No class"},
            {"section": "CAP", "winner": ""},
            {"section": "CAP", "winner": 5},
            {"section": "CSE", "winner": "CSE-417: CADalysts", "award": None},
        ]

        groups = placeholder_catalogue(payload(grand_winners=grand))

        self.assertEqual([group["title"] for group in groups if group["kind"] == "grand"], ["Grand award 1 (CSE)"])
        self.assertEqual(values(groups)["{{award 1}}"], "Software Award")

    def test_track_winners_follow_the_schedule_page_order_of_classes(self):
        sections = [
            section("ZZZ", 0, track(1, "Z", "ZZZ-1: D")),
            section("CSE", 5, track(2, "S", "CSE-2: C")),
            section("AAA", 1, track(3, "A", "AAA-3: E")),
            section("CAP", 9, track(4, "C", "CAP-4: A"), track(6, "C2", "CAP-6: B")),
        ]

        found = values(placeholder_catalogue(payload(sections=sections)))

        winners = [found[f"{{{{track winner {number}}}}}"] for number in range(1, 6)]
        self.assertEqual(winners, ["CAP-4: A", "CAP-6: B", "CSE-2: C", "ZZZ-1: D", "AAA-3: E"])
        self.assertEqual(found["{{track 2}}"], "Track 6")

    def test_without_winners_only_the_event_is_listed(self):
        groups = placeholder_catalogue(payload(grand_winners=[], sections=[section("CAP", 0, track(1, "Mechanics"))]))

        self.assertEqual([group["title"] for group in groups], ["This event"])


class CustomHtmlExamplesTest(SimpleTestCase):
    def test_each_example_passes_the_sanitizer_unchanged(self):
        self.assertEqual(
            [example["label"] for example in CUSTOM_HTML_EXAMPLES],
            ["Big congratulations banner", "Winner spotlight card", "Sponsor thank-you line"],
        )
        self.assertEqual(len({example["key"] for example in CUSTOM_HTML_EXAMPLES}), len(CUSTOM_HTML_EXAMPLES))
        for example in CUSTOM_HTML_EXAMPLES:
            with self.subTest(example=example["key"]):
                self.assertEqual(sanitize_custom_html(example["html"]), example["html"].strip())
                self.assertNotIn("&", example["html"])

    def test_the_examples_and_the_starting_html_use_synced_info_the_page_offers(self):
        offered = set(values(placeholder_catalogue(payload())))
        starter = "\n".join(line for line in CUSTOM_HTML_EXAMPLE.splitlines() if not line.startswith("<!--"))
        examples = [("starter", starter)] + [(example["key"], example["html"]) for example in CUSTOM_HTML_EXAMPLES]
        for key, html in examples:
            with self.subTest(example=key):
                used = set(re.findall(r"\{\{[^{}]+\}\}", html))
                self.assertTrue(used)
                self.assertLessEqual(used, offered)
