"""The export request form and the parsing of what the responses list posts to it (ids, filter summary)."""

import json
import re

from django import forms
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME

from ...constants import ExportFormat, ExportScope
from ...services.exports import request_export
from ...services.exports.requests import exportable_forms

MAX_RESPONSE_IDS = 50_000
MAX_SUMMARY_CHARS = 5_000
TOO_MANY_IDS = (
    f"More than {MAX_RESPONSE_IDS:,} responses were chosen; one export holds at most that many. Narrow the list's "
    "filters, or export all responses from the form's Responses tab."
)
_ID_SPLIT_RE = re.compile(r"[\s,]+")

FORMAT_HELP = {
    ExportFormat.CSV: "One row per submission, UTF-8 (opens in Excel, Numbers and Google Sheets).",
    ExportFormat.XLSX: "An Excel workbook with the same columns, phone numbers and other digits kept as text.",
    ExportFormat.ATTACHMENTS_ZIP: "Only the uploaded files, one folder per submission.",
    ExportFormat.COMPLETE_ZIP: "Responses.xlsx, Responses.csv and every uploaded file in one archive.",
}


class ExportRequestForm(forms.Form):
    form = forms.ModelChoiceField(queryset=None, label="Form", empty_label="Choose a form")
    format = forms.ChoiceField(choices=ExportFormat.choices, widget=forms.RadioSelect, label="Format")
    scope = forms.ChoiceField(
        choices=ExportScope.choices, widget=forms.HiddenInput, initial=ExportScope.ALL, required=False
    )
    # Not length-checked here: an unusable summary is dropped (``parse_filter_summary``), never a hidden-field error.
    filter_summary = forms.CharField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["form"].queryset = exportable_forms(user).order_by("title")

    def start(self, actor, response_ids, *, reviewed_ids=None):
        """Submit the validated UI or API selection through the same quota, audit and dispatch path."""
        data = self.cleaned_data
        return request_export(
            form=data["form"],
            actor=actor,
            fmt=data["format"],
            scope=data["scope"],
            response_ids=response_ids,
            filter_summary=parse_filter_summary(data["filter_summary"]),
            reviewed_ids=reviewed_ids,
        )

    def clean_scope(self):
        """No scope (a link from the form's Responses tab) means every submitted response."""
        return self.cleaned_data.get("scope") or ExportScope.ALL


def posted_response_ids(data) -> list[str]:
    """Distinct response ids from ``response_ids`` (repeated, or comma/space separated) and Django's action
    checkboxes, in order. Reading stops one past ``MAX_RESPONSE_IDS``: more than that is refused (``TOO_MANY_IDS``),
    never silently cut short."""
    ids: dict[str, None] = {}
    for value in [*data.getlist("response_ids"), *data.getlist(ACTION_CHECKBOX_NAME)]:
        for part in _ID_SPLIT_RE.split(str(value)):
            if part:
                ids[part] = None
            if len(ids) > MAX_RESPONSE_IDS:
                return list(ids)
    return list(ids)


def parse_filter_summary(raw) -> dict:
    """The responses list's description of its filters (a JSON object), or ``{}`` when absent or malformed."""
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip() or len(raw) > MAX_SUMMARY_CHARS:
        return {}
    try:
        parsed = json.loads(raw)
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}
