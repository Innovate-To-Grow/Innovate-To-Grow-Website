"""File upload answers: a list of upload ids, each one an upload the respondent may attach to this question."""

from django.utils import timezone

from apps.dynamic_forms.services.schema import resolved_config
from apps.dynamic_forms.services.submissions.common.versions import questions_by_id, version_items
from apps.dynamic_forms.services.uploads.access.binding import draft_uploads, usable_uploads
from apps.dynamic_forms.services.uploads.intake.limits import MB, allowed_types, max_file_bytes

from .context import INVALID, AnswerOutcome, FieldProblem, normalized

UNAVAILABLE_MESSAGE = "One of the attached files is no longer available. Remove it and upload it again."
TOTAL_MESSAGE = "Your files add up to more than the {limit} MB allowed for this form."


def _allowed(upload, config: dict) -> bool:
    return upload.extension in allowed_types(config) and upload.size <= max_file_bytes(config)


def _metadata(upload) -> dict:
    return {
        "upload_id": str(upload.pk),
        "name": upload.original_name,
        "size": upload.size,
        "content_type": upload.content_type,
    }


def restore_draft_files(form, draft, answers: dict) -> tuple[dict, list[str]]:
    """Filter the outgoing copy of the answers and resolve all file questions with one read."""
    questions = questions_by_id(version_items(draft.version))
    requested = {}
    for field_id, item in questions.items():
        if item["type"] != "file_upload" or not answers.get(field_id):
            continue
        try:
            requested[field_id] = normalized(item, answers[field_id]) or []
        except FieldProblem:
            # Drafts are only shape-checked. Never pass a malformed id to the database.
            requested[field_id] = []

    ids = {pk for group in requested.values() for pk in group}
    found = draft_uploads(form=form, draft=draft, upload_ids=ids, now=timezone.now())
    files, unavailable = {}, []
    for field_id, upload_ids in requested.items():
        item = questions[field_id]
        config = resolved_config(item)
        valid = [
            _metadata(upload)
            for pk in upload_ids
            if (upload := found.get((field_id, pk))) is not None and _allowed(upload, config)
        ]
        if not valid or len(valid) != len(upload_ids):
            unavailable.append(item.get("label") or "Untitled question")
        answers[field_id] = [file["upload_id"] for file in valid] or None
        if valid:
            files[field_id] = valid
    return files, unavailable


def file_answer(ctx, item: dict, raw) -> AnswerOutcome:
    upload_ids = normalized(item, raw)
    if not upload_ids:
        return AnswerOutcome()
    found = usable_uploads(
        form=ctx.form,
        version=ctx.version,
        field_id=item["id"],
        principal=ctx.principal,
        upload_ids=upload_ids,
        now=ctx.now,
        editing=ctx.editing,
    )
    config = resolved_config(item)
    uploads = [found.get(upload_id) for upload_id in upload_ids]
    if any(upload is None or not _allowed(upload, config) for upload in uploads):
        raise FieldProblem(INVALID, UNAVAILABLE_MESSAGE)
    files = [_metadata(upload) for upload in uploads]
    return AnswerOutcome(value=upload_ids, extras={"files": files}, uploads=uploads)


def total_problem(plan, settings: dict) -> str | None:
    """The message when the submission's files together exceed ``max_total_upload_mb``."""
    limit = int(settings.get("max_total_upload_mb") or 1)
    if sum(upload.size for upload in plan.uploads) > limit * MB:
        return TOTAL_MESSAGE.format(limit=limit)
    return None
