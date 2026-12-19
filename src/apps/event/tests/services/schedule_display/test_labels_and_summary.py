"""Where each award label comes from, and the plain-language summary and change list the admin shows."""

from django.test import SimpleTestCase

from apps.event.services.schedule_display import (
    award_label_sources,
    describe_changes,
    describe_label_source,
    display_summary,
    neutral_award_label,
    normalize_winners_display,
)
from apps.event.services.schedule_display.labels import label_class_codes, sheet_award_labels

GRAND = [
    {"section": "CSE", "winner": "CSE-417: CADalysts", "award": "TriCal Software Award"},
    {"section": "CAP", "winner": "CAP-202: Once Upon a Spine", "award": ""},
    {"section": "CAP", "winner": "CAP-208: Boll Busters", "award": "TriCal Engineering Award"},
    "not a winner",
]


class NeutralLabelTest(SimpleTestCase):
    def test_sponsor_neutral_defaults_mirror_the_site(self):
        # The same names as GRAND_AWARD_LABELS in pages/src/routes/events/SchedulePage/winners/winnersModel.ts.
        expected = {
            "CAP": "Engineering Award",
            "CSE": "Software Award",
            "CEE": "Civil & Environmental Award",
            "ENGSL": "Engineering Award",
            "XYZ": "Grand Award",
        }
        self.assertEqual({code: neutral_award_label(code) for code in expected}, expected)


class AwardLabelSourcesTest(SimpleTestCase):
    def test_typed_label_beats_the_sheet_which_beats_the_default(self):
        display = normalize_winners_display({"award_labels": {"CSE": "Software Prize"}})

        sources = award_label_sources(["CAP", "CEE", "CSE"], GRAND, display)

        self.assertEqual(
            [(item["code"], item["label"], item["source"]) for item in sources],
            [
                ("CAP", "TriCal Engineering Award", "sheet"),
                ("CEE", "Civil & Environmental Award", "default"),
                ("CSE", "Software Prize", "custom"),
            ],
        )
        self.assertEqual(sources[2]["sheet"], "TriCal Software Award")
        self.assertEqual(sources[2]["default"], "Software Award")

    def test_sheet_labels_take_the_first_named_award_of_each_class(self):
        self.assertEqual(sheet_award_labels(GRAND), {"CSE": "TriCal Software Award", "CAP": "TriCal Engineering Award"})

    def test_label_fields_cover_sections_winners_and_typed_labels_in_the_schedule_order(self):
        display = normalize_winners_display({"award_labels": {"OLD": "Left over"}})

        codes = label_class_codes(["CSE", "XYZ", "CAP"], [*GRAND, {"section": "ENGSL", "winner": "E-1"}], display)

        self.assertEqual(codes, ["CAP", "ENGSL", "CSE", "XYZ", "OLD"])

    def test_each_source_reads_as_one_line(self):
        rows = {
            "custom": {"source": "custom", "label": "Software Prize", "sheet": "TriCal Software Award"},
            "custom-no-sheet": {"source": "custom", "label": "Software Prize", "sheet": ""},
            "sheet": {"source": "sheet", "label": "TriCal Engineering Award", "sheet": "TriCal Engineering Award"},
            "default": {"source": "default", "label": "Engineering Award", "sheet": ""},
        }
        self.assertEqual(
            {key: describe_label_source(item) for key, item in rows.items()},
            {
                "custom": "Typed here: Software Prize (the sheet says TriCal Software Award)",
                "custom-no-sheet": "Typed here: Software Prize",
                "sheet": "From the sheet: TriCal Engineering Award",
                "default": "Default: Engineering Award",
            },
        )


class DisplaySummaryTest(SimpleTestCase):
    def test_summaries(self):
        defaults = normalize_winners_display({})
        card = normalize_winners_display({"grand": {"style": "card"}})
        hidden_parts = normalize_winners_display({"grand": {"show": False}, "tracks": {"show": False}})
        typed = normalize_winners_display({"award_labels": {"CSE": "X", "CAP": "Y"}})

        self.assertEqual(display_summary(True, card, GRAND), "Shown · Card style · Labels from the sheet")
        self.assertEqual(display_summary(False, defaults, []), "Hidden · Line style")
        self.assertEqual(
            display_summary(True, hidden_parts, GRAND), "Shown · Grand awards hidden · Track winners hidden"
        )
        self.assertEqual(display_summary(True, typed, GRAND), "Shown · Line style · Custom labels: CAP, CSE")
        self.assertEqual(
            display_summary(True, defaults, [{"section": "CAP", "winner": "W"}]), "Shown · Line style · Default labels"
        )


class DescribeChangesTest(SimpleTestCase):
    def test_nothing_changed(self):
        display = normalize_winners_display({})
        self.assertEqual(describe_changes(True, display, True, display), [])

    def test_each_change_is_one_readable_entry(self):
        before = normalize_winners_display({"award_labels": {"CSE": "Old"}})
        after = normalize_winners_display(
            {
                "heading": "Champions",
                "show_event_name": False,
                "grand": {"show": False, "style": "card"},
                "award_labels": {"CAP": "TriCal Engineering Award"},
                "tracks": {"show": False},
            }
        )

        self.assertEqual(
            describe_changes(False, before, True, after),
            [
                "Show winners: off → on",
                "Heading: 'Winners!' → 'Champions'",
                "Event name after the heading: on → off",
                "Grand awards: shown → hidden",
                "Grand-award style: line → card",
                "Track winners: shown → hidden",
                "CSE label: 'Old' → ''",
                "CAP label: '' → 'TriCal Engineering Award'",
            ],
        )
