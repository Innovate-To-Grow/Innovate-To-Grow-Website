"""The Winners display form: one label field per class, the saved settings as its initial values, and validation."""

from apps.event.admin.schedule.winners_form import WinnersDisplayForm
from apps.event.tests.admin.winners_display.cases import WinnersDisplayCase


class WinnersDisplayFormTest(WinnersDisplayCase):
    def test_one_award_label_field_per_class_in_the_schedule_order(self):
        self.schedule.grand_winners = [*self.schedule.grand_winners, {"section": "ENGSL", "winner": "E-1"}]
        self.schedule.winners_display = {"award_labels": {"OLD": "Left from an earlier sync"}}

        form = WinnersDisplayForm(schedule=self.schedule)

        labels = [name for name in form.fields if name.startswith("award_label_")]
        self.assertEqual(labels, ["award_label_CAP", "award_label_ENGSL", "award_label_CSE", "award_label_OLD"])
        self.assertEqual(form.fields["award_label_CAP"].label, "Engineering Capstone (CAP)")
        self.assertEqual(form.fields["award_label_OLD"].label, "OLD")
        self.assertEqual(form.fields["award_label_CSE"].max_length, 80)

    def test_initial_values_are_the_saved_settings(self):
        self.schedule.show_winners = True
        self.schedule.winners_display = {
            "heading": "Champions",
            "grand": {"style": "card"},
            "award_labels": {"CSE": "X"},
        }

        initial = WinnersDisplayForm(schedule=self.schedule).initial

        self.assertEqual(
            initial,
            {
                "show_winners": True,
                "heading": "Champions",
                "show_event_name": True,
                "grand_show": True,
                "grand_style": "card",
                "tracks_show": True,
                "award_label_CSE": "X",
            },
        )

    def test_apply_stores_only_the_changes_and_a_blank_label_removes_the_override(self):
        self.schedule.winners_display = {"award_labels": {"CAP": "Old name", "CSE": "Software Prize"}}
        form = WinnersDisplayForm(
            self.form_data(show_winners="on", grand_style="card", award_label_CSE="Software Prize"),
            schedule=self.schedule,
        )

        self.assertTrue(form.is_valid(), form.errors)
        form.apply(self.schedule)

        self.assertIs(self.schedule.show_winners, True)
        self.assertEqual(
            self.schedule.winners_display,
            {"version": 1, "grand": {"style": "card"}, "award_labels": {"CSE": "Software Prize"}},
        )

    def test_defaults_store_an_empty_object(self):
        self.schedule.winners_display = {"version": 1, "grand": {"style": "card"}}
        form = WinnersDisplayForm(self.form_data(heading="Winners!"), schedule=self.schedule)

        self.assertTrue(form.is_valid(), form.errors)
        form.apply(self.schedule)

        self.assertEqual(self.schedule.winners_display, {})

    def test_too_long_text_and_unknown_styles_are_refused(self):
        form = WinnersDisplayForm(
            self.form_data(heading="H" * 61, grand_style="hero", award_label_CAP="L" * 81), schedule=self.schedule
        )

        self.assertFalse(form.is_valid())
        self.assertEqual(set(form.field_errors()), {"heading", "grand_style", "award_label_CAP"})
        self.assertEqual(form.field_errors()["heading"], ["Ensure this value has at most 60 characters (it has 61)."])

    def test_label_rows_say_where_each_label_comes_from(self):
        self.schedule.winners_display = {"award_labels": {"CSE": "Software Prize"}}

        rows = {row["code"]: row for row in WinnersDisplayForm(schedule=self.schedule).label_rows()}

        self.assertEqual(rows["CAP"]["source_text"], "From the sheet: TriCal Engineering Award")
        self.assertEqual(rows["CSE"]["source_text"], "Typed here: Software Prize")
        self.assertEqual(rows["CAP"]["field"].name, "award_label_CAP")

    def test_label_rows_after_a_refused_save_describe_what_was_typed(self):
        form = WinnersDisplayForm(self.form_data(heading="H" * 61, award_label_CAP="Typed"), schedule=self.schedule)

        rows = {row["code"]: row for row in form.label_rows()}

        self.assertEqual(rows["CAP"]["source_text"], "Typed here: Typed (the sheet says TriCal Engineering Award)")
        self.assertEqual(rows["CSE"]["source_text"], "Default: Software Award")
