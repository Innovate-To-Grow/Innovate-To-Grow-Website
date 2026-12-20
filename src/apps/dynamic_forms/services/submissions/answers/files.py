"""File upload answers: a list of upload ids, each one an upload the respondent may attach to this question."""

from apps.dynamic_forms.services.schema import resolved_config
from apps.dynamic_forms.services.uploads.access.binding import usable_uploads
from apps.dynamic_forms.services.uploads.intake.limits import MB, allowed_types, max_file_bytes

from .context import INVALID, AnswerOutcome, FieldProblem, normalized

UNAVAILABLE_MESSAGE = "One of the attached files is no longer available. Remove it and upload it again."
TOTAL_MESSAGE = "Your files add up to more than the {limit} MB allowed for this form."


def _allowed(upload, config: dict) -> bool:
    return upload.extension in allowed_types(config) and upload.size <= max_file_bytes(config)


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
    files = [
        {
            "upload_id": str(upload.pk),
            "name": upload.original_name,
            "size": upload.size,
            "content_type": upload.content_type,
        }
        for upload in uploads
    ]
    return AnswerOutcome(value=upload_ids, extras={"files": files}, uploads=uploads)


def total_problem(plan, settings: dict) -> str | None:
    """The message when the submission's files together exceed ``max_total_upload_mb``."""
    limit = int(settings.get("max_total_upload_mb") or 1)
    if sum(upload.size for upload in plan.uploads) > limit * MB:
        return TOTAL_MESSAGE.format(limit=limit)
    return None
