"""The Winners display page's form: Show winners (the reveal), how the winners section looks and its custom HTML
blocks. Save and the live preview validate with this same form, so the preview always shows what Save would store.

A custom HTML block is four fields named ``custom_html-<n>-<field>``; the page's script adds, removes and reorders
blocks and numbers them in page order, and a bound form takes its blocks from the numbers it receives."""

import re

from django import forms
from django.utils.text import normalize_newlines

from ...services.schedule_display import (
    AWARD_LABEL_MAX_LENGTH,
    CUSTOM_HTML_DEFAULT_POSITION,
    CUSTOM_HTML_EXAMPLE,
    CUSTOM_HTML_MAX_BLOCKS,
    CUSTOM_HTML_MAX_LENGTH,
    CUSTOM_HTML_POSITION_LABELS,
    GRAND_STYLE_LABELS,
    GRAND_STYLES,
    HEADING_MAX_LENGTH,
    TEXT_SIZE_LABELS,
    TEXT_SIZE_TARGETS,
    award_label_sources,
    class_label_codes,
    compact_winners_display,
    describe_label_source,
    normalize_winners_display,
)

LABEL_FIELD_PREFIX = "award_label_"
SIZE_FIELD_PREFIX = "size_"  # one drop-down per part with a text size, e.g. size_heading
BLOCK_PREFIX = "custom_html"
BLOCK_FIELDS = ("id", "position", "enabled", "html")
_BLOCK_FIELD = re.compile(rf"{BLOCK_PREFIX}-(\d{{1,2}})-(?:{'|'.join(BLOCK_FIELDS)})")
CODE_PLACEHOLDER = "<p>Type HTML here, or start from an example above.</p>"


class HtmlSourceField(forms.CharField):
    """HTML as typed, with ``\\n`` line breaks (browsers send ``\\r\\n``), so the length limit counts what is stored."""

    def to_python(self, value):
        return normalize_newlines(super().to_python(value))


def block_fields() -> dict[str, forms.Field]:
    """One custom HTML block's fields, by their name after the ``custom_html-<n>-`` prefix."""
    code = forms.Textarea(
        attrs={
            "rows": 10,
            "class": "winners-custom-html-code",
            "spellcheck": "false",
            "autocapitalize": "off",
            "placeholder": CODE_PLACEHOLDER,
            "aria-describedby": "winners-custom-html-help",
        }
    )
    return {
        "id": forms.CharField(required=False, widget=forms.HiddenInput),
        "position": forms.ChoiceField(
            choices=list(CUSTOM_HTML_POSITION_LABELS.items()), initial=CUSTOM_HTML_DEFAULT_POSITION, label="Position"
        ),
        "enabled": forms.BooleanField(required=False, initial=True, label="Show this block"),
        "html": HtmlSourceField(required=False, max_length=CUSTOM_HTML_MAX_LENGTH, label="HTML", widget=code),
    }


def _block_name(index: int, name: str) -> str:
    return f"{BLOCK_PREFIX}-{index}-{name}"


class CustomHtmlBlockForm(forms.Form):
    """A new custom HTML block, its HTML the example: rendered once into the page's <template> for Add HTML block."""

    def __init__(self):
        super().__init__(prefix=f"{BLOCK_PREFIX}-__index__", initial={"html": CUSTOM_HTML_EXAMPLE})
        self.fields.update(block_fields())


def custom_html_template_row() -> dict:
    """The fields of a new block for the page's <template>; the script gives each copy its number."""
    form = CustomHtmlBlockForm()
    return {"number": "", **{name: form[name] for name in BLOCK_FIELDS}}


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
        for target, (label, hint) in TEXT_SIZE_TARGETS.items():
            field = forms.ChoiceField(choices=list(TEXT_SIZE_LABELS.items()), label=label, help_text=hint)
            self.fields[SIZE_FIELD_PREFIX + target] = field
        self.block_indexes = self._block_indexes(len(saved["custom_html"]))
        for index in self.block_indexes:
            self.fields.update({_block_name(index, name): field for name, field in block_fields().items()})

    def initial_values(self, show_winners: bool, display: dict) -> dict:
        values = {
            "show_winners": show_winners,
            "heading": display["heading"],
            "show_event_name": display["show_event_name"],
            "grand_show": display["grand"]["show"],
            "grand_style": display["grand"]["style"],
            "tracks_show": display["tracks"]["show"],
        }
        values |= {SIZE_FIELD_PREFIX + target: size for target, size in display["sizes"].items()}
        for index, block in enumerate(display["custom_html"]):
            values |= {_block_name(index, name): block[name] for name in BLOCK_FIELDS}
        return values | {LABEL_FIELD_PREFIX + code: label for code, label in display["award_labels"].items()}

    def _block_indexes(self, saved_blocks: int) -> list[int]:
        """The saved blocks' numbers, or after a POST the numbers it sends fields for, in order."""
        if not self.is_bound:
            return list(range(saved_blocks))
        return sorted({int(match[1]) for key in self.data if (match := _BLOCK_FIELD.fullmatch(key))})

    def clean(self):
        cleaned_data = super().clean()
        if len(self.block_indexes) > CUSTOM_HTML_MAX_BLOCKS:
            raise forms.ValidationError(f"The section takes at most {CUSTOM_HTML_MAX_BLOCKS} custom HTML blocks.")
        return cleaned_data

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
                "custom_html": [
                    {name: data.get(_block_name(index, name)) for name in BLOCK_FIELDS} for index in self.block_indexes
                ],
                "sizes": {target: data[SIZE_FIELD_PREFIX + target] for target in TEXT_SIZE_TARGETS},
            }
        )

    def apply(self, schedule) -> None:
        """Set Show winners and the stored settings (only what differs from the defaults) on ``schedule``; no save."""
        schedule.show_winners = self.cleaned_data["show_winners"]
        schedule.winners_display = compact_winners_display(self.display())

    def custom_html_rows(self) -> list[dict]:
        """Each custom HTML block's fields, numbered from 1 in list order (the order of blocks at the same point)."""
        return [
            {"number": number, **{name: self[_block_name(index, name)] for name in BLOCK_FIELDS}}
            for number, index in enumerate(self.block_indexes, start=1)
        ]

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
