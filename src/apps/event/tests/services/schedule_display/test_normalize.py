"""``winners_display``: the defaults (today's look), the normalizer every reader uses and what is stored."""

from django.test import SimpleTestCase

from apps.event.services.schedule_display import (
    WINNERS_DISPLAY_DEFAULTS,
    compact_winners_display,
    default_winners_display,
    has_winners_to_show,
    normalize_winners_display,
)

# The design's Appendix A, cut to the keys Phase 1 ships, plus the custom HTML blocks and text sizes added since. The
# SPA pins the same values (pages/src/__tests__/routes/events/SchedulePage/winners/winnersDisplay.test.ts).
APPENDIX_A_PHASE_1 = {
    "version": 1,
    "heading": "Winners!",
    "show_event_name": True,
    "grand": {"show": True, "style": "line"},
    "award_labels": {},
    "tracks": {"show": True},
    "custom_html": [],
    "sizes": {"heading": "default", "grand_label": "default", "grand_winner": "default", "track": "default"},
}


class WinnersDisplayDefaultsTest(SimpleTestCase):
    def test_defaults_are_todays_look(self):
        self.assertEqual(WINNERS_DISPLAY_DEFAULTS, APPENDIX_A_PHASE_1)

    def test_default_copy_cannot_change_the_defaults(self):
        copy = default_winners_display()
        copy["grand"]["style"] = "card"

        self.assertEqual(WINNERS_DISPLAY_DEFAULTS["grand"]["style"], "line")


class NormalizeWinnersDisplayTest(SimpleTestCase):
    def test_empty_missing_and_junk_give_the_defaults(self):
        for raw in ({}, None, [], "card", 7, {"grand": "card"}, {"tracks": []}):
            with self.subTest(raw=raw):
                self.assertEqual(normalize_winners_display(raw), APPENDIX_A_PHASE_1)

    def test_valid_values_are_kept(self):
        raw = {
            "version": 1,
            "heading": "Congratulations",
            "show_event_name": False,
            "grand": {"show": True, "style": "card"},
            "award_labels": {"CAP": "TriCal Engineering Award"},
            "tracks": {"show": False},
            "custom_html": [{"id": "thanks", "position": "after_heading", "html": "<p>Thanks!</p>", "enabled": False}],
            "sizes": {"heading": "large", "grand_label": "small", "grand_winner": "extra_large", "track": "default"},
        }

        self.assertEqual(normalize_winners_display(raw), raw)

    def test_unknown_and_later_phase_keys_are_dropped(self):
        raw = {
            "intro": "Hello",
            "order": "tracks_first",
            "grand": {"style": "large", "details": ["title"], "logos": True},
            "tracks": {"layout": "list"},
            "classes": {"CAP": {"tone": "navy"}},
        }

        display = normalize_winners_display(raw)

        self.assertEqual(set(display), set(APPENDIX_A_PHASE_1))
        self.assertEqual(display["grand"], {"show": True, "style": "large"})
        self.assertEqual(display["tracks"], {"show": True})

    def test_a_bad_value_falls_back_to_that_keys_default_only(self):
        raw = {
            "heading": 42,
            "show_event_name": "no",
            "grand": {"show": 0, "style": "hero"},
            "tracks": {"show": None},
            "award_labels": {"CSE": "Software Prize"},
        }

        display = normalize_winners_display(raw)

        self.assertEqual(display["heading"], "Winners!")
        self.assertIs(display["show_event_name"], True)
        self.assertEqual(display["grand"], {"show": True, "style": "line"})
        self.assertIs(display["tracks"]["show"], True)
        self.assertEqual(display["award_labels"], {"CSE": "Software Prize"})

    def test_text_is_one_trimmed_line_cut_to_its_limit(self):
        display = normalize_winners_display(
            {"heading": "  And\n the\twinners are  ", "award_labels": {"cap": "  " + "A" * 100 + " "}}
        )

        self.assertEqual(display["heading"], "And the winners are")
        self.assertEqual(display["award_labels"], {"CAP": "A" * 80})
        self.assertEqual(len(normalize_winners_display({"heading": "W" * 90})["heading"]), 60)

    def test_blank_heading_means_the_default(self):
        self.assertEqual(normalize_winners_display({"heading": "   "})["heading"], "Winners!")

    def test_award_labels_keep_class_codes_with_text_only(self):
        labels = {"CAP": " ", "CSE": "Software Prize", "bad key": "X", "": "Y", 3: "Z", "CEE": None, "ENGSL": "Service"}

        self.assertEqual(
            normalize_winners_display({"award_labels": labels})["award_labels"],
            {"CSE": "Software Prize", "ENGSL": "Service"},
        )


class HasWinnersToShowTest(SimpleTestCase):
    """The rule the SPA's hasWinnersToShow mirrors: the section shows only when a part switched on has winners."""

    def test_a_part_switched_on_needs_winners(self):
        grand = [{"section": "CAP", "winner": "CAP-202: Once Upon a Spine", "award": ""}]
        won, open_tracks = [{"tracks": [{"winner": ""}, {"winner": "CAP-203"}]}], [{"tracks": [{"winner": ""}]}]
        cases = [
            ({}, grand, open_tracks, True),
            ({}, [], won, True),
            ({}, [], open_tracks, False),
            ({"grand": {"show": False}}, grand, open_tracks, False),
            ({"grand": {"show": False}}, grand, won, True),
            ({"tracks": {"show": False}}, [], won, False),
        ]
        for settings, grand_winners, sections, expected in cases:
            with self.subTest(settings=settings, grand_winners=grand_winners, sections=sections):
                display = normalize_winners_display(settings)
                self.assertIs(has_winners_to_show(display, grand_winners, sections), expected)


class CompactWinnersDisplayTest(SimpleTestCase):
    def test_defaults_store_nothing(self):
        self.assertEqual(compact_winners_display(APPENDIX_A_PHASE_1), {})
        self.assertEqual(compact_winners_display({}), {})

    def test_only_the_changed_values_are_stored(self):
        display = normalize_winners_display({"grand": {"style": "card"}})

        self.assertEqual(compact_winners_display(display), {"version": 1, "grand": {"style": "card"}})

    def test_every_kind_of_change_is_stored(self):
        display = {
            "heading": "Champions",
            "show_event_name": False,
            "grand": {"show": False, "style": "large"},
            "award_labels": {"CAP": "TriCal Engineering Award"},
            "tracks": {"show": False},
            "custom_html": [{"id": "thanks", "position": "end_of_section", "html": "<p>Thanks!</p>", "enabled": True}],
            "sizes": {"heading": "small", "grand_label": "large", "grand_winner": "large", "track": "extra_large"},
        }

        self.assertEqual(compact_winners_display(display), {"version": 1, **display})

    def test_what_is_stored_reads_back_as_the_same_settings(self):
        display = normalize_winners_display({"heading": "Champions", "award_labels": {"CSE": "Software Prize"}})

        self.assertEqual(normalize_winners_display(compact_winners_display(display)), display)
