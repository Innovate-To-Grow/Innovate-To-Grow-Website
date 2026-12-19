"""The Winners display page's form: Show winners (the reveal) and how the winners section looks. Save and the live
preview validate with this same form, so the preview always shows what Save would store."""

from django import forms

from ...services.schedule_display import (
    AWARD_LABEL_MAX_LENGTH,
    GRAND_STYLE_LABELS,
    GRAND_STYLES,
    HEADING_MAX_LENGTH,
    award_label_sources,
    class_label_codes,
    compact_winners_display,
    describe_label_source,
    normalize_winners_display,
)

LABEL_FIELD_PREFIX = "award_label_"


class WinnersDisplayForm(forms.Form):
    show_winners = forms.BooleanField(
        required=False,
        label="Show winners on the site",
        help_text="The reveal: while this is off, visitors see no winners and the public API sends none.",
    )
    heading = forms.CharField(
        required=False, max_length=HEADING_MAX_LENGTH, label="Heading", help_text="Leave blank for “Winners!”."
    )
    show_event_name = forms.BooleanField(required=False, label="Add the event name after the heading")
    grand_show = forms.BooleanField(required=False, label="Show the grand awards")
    grand_style = forms.ChoiceField(
        choices=[(style, GRAND_STYLE_LABELS[style]) for style in GRAND_STYLES],
        widget=forms.RadioSelect,
        label="Grand-award style",
    )
    tracks_show = forms.BooleanField(required=False, label="Show the track winners")

    def __init__(self, *args, schedule, **kwargs):
        self.schedule = schedule
        saved = normalize_winners_display(schedule.winners_display)
        self.label_codes = class_label_codes(schedule, saved)
        self.class_names = dict(schedule.schedule_sections.values_list("code", "label"))
        kwargs.setdefault("initial", self.initial_values(schedule.show_winners, saved))
        super().__init__(*args, **kwargs)
        for code in self.label_codes:
            self.fields[LABEL_FIELD_PREFIX + code] = forms.CharField(
                required=False, max_length=AWARD_LABEL_MAX_LENGTH, label=self._class_title(code)
            )

    def initial_values(self, show_winners: bool, display: dict) -> dict:
        values = {
            "show_winners": show_winners,
            "heading": display["heading"],
            "show_event_name": display["show_event_name"],
            "grand_show": display["grand"]["show"],
            "grand_style": display["grand"]["style"],
            "tracks_show": display["tracks"]["show"],
        }
        return values | {LABEL_FIELD_PREFIX + code: label for code, label in display["award_labels"].items()}

    def _class_title(self, code: str) -> str:
        name = self.class_names.get(code, "")
        return f"{name} ({code})" if name and name != code else code

    def display(self) -> dict:
        """The complete settings the valid form describes (blank labels and a blank heading mean the defaults)."""
        data = self.cleaned_data
        return normalize_winners_display(
            {
                "heading": data["heading"],
                "show_event_name": data["show_event_name"],
                "grand": {"show": data["grand_show"], "style": data["grand_style"]},
                "award_labels": {code: data.get(LABEL_FIELD_PREFIX + code, "") for code in self.label_codes},
                "tracks": {"show": data["tracks_show"]},
            }
        )

    def apply(self, schedule) -> None:
        """Set Show winners and the stored settings (only what differs from the defaults) on ``schedule``; no save."""
        schedule.show_winners = self.cleaned_data["show_winners"]
        schedule.winners_display = compact_winners_display(self.display())

    def label_rows(self) -> list[dict]:
        """Each class's label field, with the label it shows now and the sheet's and the default label behind it."""
        sources = award_label_sources(self.label_codes, self.schedule.grand_winners, self._shown_display())
        return [
            {**item, "field": self[LABEL_FIELD_PREFIX + item["code"]], "source_text": describe_label_source(item)}
            for item in sources
        ]

    def _shown_display(self) -> dict:
        """The settings the form shows: the saved ones, or after a refused Save the labels as typed (cut to length)."""
        if not self.is_bound:
            return normalize_winners_display(self.schedule.winners_display)
        if self.is_valid():
            return self.display()
        typed = {code: self.data.get(LABEL_FIELD_PREFIX + code, "") for code in self.label_codes}
        return normalize_winners_display({"award_labels": typed})

    def field_errors(self) -> dict[str, list[str]]:
        return {name: [str(message) for message in messages] for name, messages in self.errors.items()}
