"""What the response page shows: the answers exactly as submitted (labels, values, verification, files), with
questions that are no longer in the form marked as retired, and the facts about the submission.

File links are made per viewer: a signed five-minute download link for Admins with ``download_files`` (none while a
file is quarantined), and quarantine/release links for Admins with ``review_responses``.
"""

from django.template.defaultfilters import filesizeformat
from django.urls import reverse

from ...constants import LAYOUT_TYPES, ScanStatus, SourceKind
from ...services.answers import display_value, document_entries
from ..attachments import download_url
from ..common import EMPTY, has, local_time
from .columns import CONTACT_TYPES, contact_counts, source_text

RETIRED_NOTE = "Retired: this question is no longer in the form."
VERIFICATION_LABELS = {"account_contact": "verified account contact", "form_code": "verified with a code"}


def current_question_ids(form) -> set[str]:
    """Ids of the questions in the live version and in the draft (a question in either is not retired)."""
    ids = set()
    schemas = [form.draft_schema, form.published_version.schema if form.published_version_id else None]
    for schema in schemas:
        items = (schema or {}).get("items") if isinstance(schema, dict) else None
        ids |= {
            item.get("id") for item in items or [] if isinstance(item, dict) and item.get("type") not in LAYOUT_TYPES
        }
    return ids


def verification_text(entry) -> str:
    if entry.get("type") not in CONTACT_TYPES or entry.get("value") in (None, ""):
        return ""
    if entry.get("verified") is True:
        return f"Verified ({VERIFICATION_LABELS.get(entry.get('verification'), 'verified')})"
    return "Not verified"


def _upload_actions(upload, can_review) -> dict:
    if not can_review:
        return {}
    name = "release" if upload.scan_status == ScanStatus.QUARANTINED else "quarantine"
    url = reverse(f"admin:dynamic_forms_dynamicformresponse_upload_{name}", args=[upload.pk])
    return {"action_url": url, "action_title": "Release" if name == "release" else "Quarantine"}


def file_row(meta, uploads, request, *, can_download, can_review) -> dict:
    upload = uploads.get(str(meta.get("upload_id")))
    row = {
        "name": str(meta.get("name") or "file"),
        "size": filesizeformat(meta.get("size") or 0),
        "content_type": str(meta.get("content_type") or ""),
        "missing": upload is None,
    }
    if upload is None:
        return row
    quarantined = upload.scan_status == ScanStatus.QUARANTINED
    row["quarantined"] = quarantined
    row["quarantine_reason"] = upload.quarantine_reason if quarantined else ""
    if can_download and not quarantined:
        row["download_url"] = download_url(upload, request.user)
        row["inline_url"] = download_url(upload, request.user, inline=True)
    row.update(_upload_actions(upload, can_review))
    return row


def answer_rows(request, response, *, include_downloads=True) -> list[dict]:
    form = response.form
    current = current_question_ids(form)
    uploads = {str(upload.pk): upload for upload in response.uploads.all()}
    can_download = include_downloads and has(request, form, "download_files")
    can_review = has(request, form, "review_responses")
    rows = []
    for entry in document_entries(response.answers):
        files = entry.get("files") if isinstance(entry.get("files"), list) else []
        rows.append(
            {
                "id": entry["id"],
                "label": str(entry.get("label") or entry["id"]),
                "display": display_value(entry) if entry.get("value") is not None else "",
                "retired": entry["id"] not in current,
                "verification": verification_text(entry),
                "files": [
                    file_row(meta, uploads, request, can_download=can_download, can_review=can_review)
                    for meta in files
                    if isinstance(meta, dict)
                ],
            }
        )
    return rows


def response_facts(response) -> list[tuple[str, str]]:
    verified, unverified = contact_counts(response.answers)
    facts = [
        ("Form", response.form.title),
        ("Number", f"#{response.number}" if response.number else "Draft (not submitted)"),
        ("Submitted", local_time(response.submitted_at)),
        ("Version", f"Version {response.version.number}"),
        ("Respondent", response.respondent_label or "Guest"),
        ("Account", "Signed-in member" if response.member_ref else "Guest (no account)"),
        ("Source", source_text(response)),
        ("Verified contacts", f"{verified} verified, {unverified} not verified" if verified or unverified else EMPTY),
        ("Revision", str(response.revision)),
    ]
    if response.source_kind == SourceKind.PAGE and response.source_page_id is None:
        facts.append(("Source page", "The page this was submitted from has been deleted."))
    if response.reviewed:
        facts.append(("Reviewed", local_time(response.reviewed_at)))
    return facts
