"""Text sizes in ``winners_display``: one size per part, kept only when valid, stored only when changed, and how the
admin summary and change log describe them."""

from django.test import SimpleTestCase

from apps.event.services.schedule_display import (
    DEFAULT_TEXT_SIZE,
    TEXT_SIZE_LABELS,
    TEXT_SIZE_TARGETS,
    TEXT_SIZES,
    WINNERS_DISPLAY_DEFAULTS,
    compact_winners_display,
    default_winners_display,
    describe_changes,
    display_summary,
    normalize_winners_display,
)
from apps.event.services.schedule_display.normalize import normalize_text_sizes

DEFAULT_SIZES = {"heading": "default", "grand_label": "default", "grand_winner": "default", "track": "default"}


class TextSizeChoicesTest(SimpleTestCase):
    def test_four_parts_and_four_sizes_with_default_the_original_look(self):
        # The SPA pins the same names in the same order (WINNERS_TEXT_SIZE_TARGETS and WINNERS_TEXT_SIZES in
        # pages/src/features/events/api/winnersDisplay.ts) and owns the scale (TEXT_SIZE_SCALE in winnersModel.ts).
        self.assertEqual(list(TEXT_SIZE_TARGETS), ["heading", "grand_label", "grand_winner", "track"])
        self.assertEqual(TEXT_SIZES, ("small", "default", "large", "extra_large"))
        self.assertEqual(DEFAULT_TEXT_SIZE, "default")
        self.assertEqual(list(TEXT_SIZE_LABELS.values()), ["Small", "Default", "Large", "Extra large"])
        names = [name for name, _hint in TEXT_SIZE_TARGETS.values()]
        self.assertEqual(names, ["Heading", "Grand award labels", "Grand award winners", "Track winners"])


class NormalizeTextSizesTest(SimpleTestCase):
    def test_missing_empty_and_junk_mean_default_everywhere(self):
        for raw in ({}, {"sizes": None}, {"sizes": {}}, {"sizes": []}, {"sizes": "large"}, {"sizes": 3}):
            with self.subTest(raw=raw):
                self.assertEqual(normalize_winners_display(raw)["sizes"], DEFAULT_SIZES)

    def test_every_size_is_kept_for_every_part(self):
        for size in TEXT_SIZES:
            with self.subTest(size=size):
                sizes = dict.fromkeys(TEXT_SIZE_TARGETS, size)
                self.assertEqual(normalize_winners_display({"sizes": sizes})["sizes"], sizes)

    def test_a_bad_size_falls_back_to_default_for_that_part_only(self):
        raw = {"heading": "huge", "grand_label": "LARGE", "grand_winner": 1.5, "track": "small", "footer": "large"}

        self.assertEqual(normalize_text_sizes(raw), {**DEFAULT_SIZES, "track": "small"})

    def test_sizes_leave_the_other_settings_alone(self):
        display = normalize_winners_display({"grand": {"style": "card"}, "sizes": {"heading": "large"}})

        self.assertEqual(display["grand"], {"show": True, "style": "card"})
        self.assertEqual(display["heading"], "Winners!")
        self.assertEqual(display["sizes"], {**DEFAULT_SIZES, "heading": "large"})

    def test_changing_a_copy_cannot_change_the_default_sizes(self):
        default_winners_display()["sizes"]["heading"] = "large"
        normalize_winners_display({})["sizes"]["track"] = "small"

        self.assertEqual(WINNERS_DISPLAY_DEFAULTS["sizes"], DEFAULT_SIZES)


class CompactTextSizesTest(SimpleTestCase):
    def test_only_the_changed_sizes_are_stored(self):
        display = normalize_winners_display({"sizes": {"heading": "large", "track": "default"}})

        self.assertEqual(compact_winners_display(display), {"version": 1, "sizes": {"heading": "large"}})

    def test_default_and_invalid_sizes_store_nothing(self):
        self.assertEqual(compact_winners_display({"sizes": DEFAULT_SIZES}), {})
        self.assertEqual(compact_winners_display({"sizes": {"heading": "giant", "track": None}}), {})

    def test_what_is_stored_reads_back_as_the_same_sizes(self):
        display = normalize_winners_display({"sizes": {"grand_label": "small", "grand_winner": "extra_large"}})

        self.assertEqual(normalize_winners_display(compact_winners_display(display)), display)


class TextSizeSummaryTest(SimpleTestCase):
    def test_the_summary_names_the_parts_that_are_not_the_default_size(self):
        sized = normalize_winners_display({"sizes": {"heading": "large", "track": "small", "grand_label": "default"}})
        every = normalize_winners_display({"sizes": dict.fromkeys(TEXT_SIZE_TARGETS, "extra_large")})

        self.assertEqual(
            display_summary(False, sized, []), "Hidden · Line style · Text sizes: heading large, track winners small"
        )
        self.assertEqual(
            display_summary(True, every, []),
            "Shown · Line style · Text sizes: heading extra large, grand award labels extra large, "
            "grand award winners extra large, track winners extra large",
        )
        self.assertEqual(display_summary(False, normalize_winners_display({}), []), "Hidden · Line style")

    def test_each_size_change_is_one_readable_entry_in_page_order(self):
        before = normalize_winners_display({"sizes": {"track": "large", "grand_label": "small"}})
        after = normalize_winners_display({"sizes": {"heading": "extra_large", "grand_label": "small"}})

        self.assertEqual(
            describe_changes(True, before, True, after),
            ["Heading text size: default → extra large", "Track winners text size: large → default"],
        )

    def test_size_changes_come_after_the_label_changes(self):
        before = normalize_winners_display({})
        after = normalize_winners_display({"award_labels": {"CAP": "Prize"}, "sizes": {"grand_winner": "small"}})

        self.assertEqual(
            describe_changes(False, before, False, after),
            ["CAP label: '' → 'Prize'", "Grand award winners text size: default → small"],
        )
