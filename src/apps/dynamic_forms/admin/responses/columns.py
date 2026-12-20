"""Columns of the responses list. Everything shown comes from the response's own snapshot (labels and values as
submitted), so it stays readable after the form, the member or the source page changed. When the list is filtered
to one form, up to ``ANSWER_COLUMNS`` answers of that form's current questions are added as columns."""

from django.contrib import admin
from django.utils.html import format_html
from unfold.decorators import display

from ...constants import LAYOUT_TYPES, SourceKind
from ...services.answers import display_value, document_entries, entries_by_id, snapshot_upload_ids
from ..common import EMPTY, local_time

ANSWER_COLUMNS = 4
ANSWER_TEXT_LIMIT = 80
CONTACT_TYPES = ("email", "phone")


def contact_counts(answers) -> tuple[int, int]:
    """``(verified, unverified)`` supplied email/phone answers of a stored answers document."""
    verified = unverified = 0
    for entry in document_entries(answers):
        if entry.get("type") in CONTACT_TYPES and entry.get("value") not in (None, ""):
            if entry.get("verified") is True:
                verified += 1
            else:
                unverified += 1
    return verified, unverified


def source_text(obj) -> str:
    if obj.source_kind == SourceKind.STANDALONE:
        return "Standalone page"
    if obj.source_kind != SourceKind.PAGE:
        return EMPTY
    name = obj.source_title or obj.source_route or "Page"
    label = f"{name} ({obj.source_route})" if obj.source_title and obj.source_route else name
    return label if obj.source_page_id else f"{label} — deleted page"


def shorten(text: str, limit: int = ANSWER_TEXT_LIMIT) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else f"{text[: limit - 1]}…"


def answer_column(item_id: str, label: str):
    """A list column showing one question's answer (plain text, shortened)."""

    @admin.display(description=shorten(label or item_id, 40))
    def column(obj):
        entry = entries_by_id(obj.answers).get(item_id)
        text = shorten(display_value(entry)) if entry else ""
        return text or EMPTY

    column.__name__ = f"answer_{item_id}"
    return column


def answer_columns(form) -> list:
    """Columns for the first questions of ``form``'s published version (the draft when never published)."""
    version = form.published_version
    schema = version.schema if version is not None else form.draft_schema
    items = (schema or {}).get("items") or []
    questions = [item for item in items if isinstance(item, dict) and item.get("type") not in LAYOUT_TYPES]
    return [answer_column(item["id"], item.get("label") or "") for item in questions[:ANSWER_COLUMNS]]


class ResponseColumnsMixin:
    @display(description="Number", ordering="number")
    def number_column(self, obj):
        return f"#{obj.number}" if obj.number else "Draft"

    @display(description="Form", ordering="form__title")
    def form_column(self, obj):
        return obj.form.title

    @display(description="Submitted", ordering="submitted_at")
    def submitted_column(self, obj):
        return local_time(obj.submitted_at)

    @display(description="Source")
    def source_column(self, obj):
        return source_text(obj)

    @display(description="Version", ordering="version__number")
    def version_column(self, obj):
        return f"v{obj.version.number}"

    @display(description="Respondent", ordering="respondent_label")
    def respondent_column(self, obj):
        label = obj.respondent_label or "Guest"
        if obj.member_ref:
            return format_html(
                '{} <span class="text-font-subtle-light dark:text-font-subtle-dark">(member)</span>', label
            )
        return label

    @display(description="Verified contacts")
    def verification_column(self, obj):
        verified, unverified = contact_counts(obj.answers)
        if not verified and not unverified:
            return EMPTY
        parts = [f"{verified} verified"] if verified else []
        parts += [f"{unverified} not verified"] if unverified else []
        return ", ".join(parts)

    @display(description="Files")
    def attachments_column(self, obj):
        """Files of the current answers (files replaced in a respondent edit are not counted)."""
        return len(snapshot_upload_ids(obj.answers))

    @display(description="Reviewed", boolean=True, ordering="reviewed")
    def reviewed_column(self, obj):
        return obj.reviewed
