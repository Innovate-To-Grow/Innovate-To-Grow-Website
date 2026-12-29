"""Member imports reuse staged analysis, per-row choices, stale checks and lockout policy. No passwords in MCP."""

from django.urls import reverse

from apps.authn.admin.members.import_ import confirm_views, views
from apps.authn.admin.members.import_.rights import _require_access, batch_context
from apps.authn.models import Member, MemberImportBatch

from ...oauth.urls import issuer
from ...tools.admin.related.uploads import upload
from ...tools.core import ToolError
from ...tools.core.admin_request import model_admin_for
from ..framework.registry import FILE, FLAG, PK, TEXT, Plan, register_operation
from .member_review import confirmation, public_summary, row_details

IMPORT = "authn_member_import_"
BATCH = "authn.MemberImportBatch"
VERSION = {"type": "integer", "minimum": 0}
CHOICE = {
    "type": "object",
    "required": ["row"],
    "properties": {"row": {"type": "integer", "minimum": 1}, "choice": TEXT, "ticks": {"type": "array", "items": TEXT}},
    "additionalProperties": False,
}


@register_operation(
    "members.stage",
    "Stage an Excel workbook for review. New accounts receive random passwords.",
    "authn.Member",
    permission="view",
    fields={"file": FILE, "mode": {"enum": list(MemberImportBatch.Mode.values)}, "upload_anyway": FLAG},
    optional=("upload_anyway",),
    routes=(IMPORT + "excel",),
)
def stage(inv):
    _require_access(inv.ma, inv.request)
    data = {"mode": inv.params["mode"], "upload_anyway": inv.params.get("upload_anyway", False)}
    form = views.MemberImportForm(
        data, {"excel_file": upload(inv.params["file"])}, can_update=inv.ma.has_change_permission(inv.request)
    )
    if not form.is_valid():
        raise ToolError(str(form.errors.get_json_data()))
    read = views.read_member_upload(form.cleaned_data["excel_file"])
    if read.error or not read.rows:
        raise ToolError(read.error or "No member rows below the header.")
    repeats = views.repeat_uploads(read.file_sha256)
    if repeats and not data["upload_anyway"]:
        raise ToolError("This workbook was previously uploaded. Review the earlier import or request upload_anyway.")
    inv.ctx.bind_state([str(b.pk) for b in repeats])

    def commit():
        batch, _ = views.stage_member_upload(inv.ma, inv.request, form, read)
        if not batch:
            raise ToolError("This workbook was already staged. Review the existing import.")
        return {"batch": str(batch.pk), "version": batch.choices_version}

    return Plan(
        {
            "rows": len(read.rows),
            "sha256": read.file_sha256,
            "previous_uploads": len(repeats),
            "password_bearing_browser_url": issuer() + reverse("admin:authn_member_import_excel"),
            "password_bearing_instruction": "If the workbook needs a supplied password, upload it and enter the password in signed-in Admin.",
        },
        commit,
    )


def member_admin(inv, *, write=False):
    ma = model_admin_for(Member)
    _require_access(ma, inv.request)
    if write:
        if inv.obj.status != views.Status.REVIEW or views.is_expired(inv.obj):
            raise ToolError("The review has expired or closed.")
        if inv.params["version"] != inv.obj.choices_version:
            raise ToolError("The choices have changed. Read members.review again.")
    return ma


@register_operation(
    "members.review",
    "Read staged rows, choices or final import results.",
    BATCH,
    read=True,
    permission="view",
    fields={"pk": PK, "offset": VERSION},
    optional=("offset",),
    routes=(IMPORT + "review", IMPORT + "result"),
)
def review(inv):
    member_admin(inv)
    batch = inv.obj
    offset = inv.params.get("offset", 0)
    rows = []
    if not views.is_expired(batch):
        rows = [row_details(row) for row in batch.rows.order_by("row_number")[offset : offset + 25]]
    inv.ctx.count_rows(len(rows))
    return Plan(
        {
            "status": batch.status,
            "version": batch.choices_version,
            "summary": public_summary(batch),
            "rows": rows,
            "next_offset": offset + 25 if rows and offset + 25 < batch.row_count else None,
        }
    )


@register_operation(
    "members.choices",
    "Save reviewed row choices, risky ticks or a bulk selection.",
    BATCH,
    permission="view",
    fields={
        "pk": PK,
        "version": VERSION,
        "rows": {"type": "array", "items": CHOICE},
        "command": {"type": "string", "pattern": "^(save|skipall|(reset|bulk|tickall):[a-zA-Z0-9_-]+)$"},
        "bulk": {"type": "object", "additionalProperties": TEXT},
    },
    optional=("rows", "command", "bulk"),
    routes=(IMPORT + "review",),
)
def choices(inv):
    member_admin(inv, write=True)
    rows = inv.params.get("rows", [])
    posted = {r["row"]: (r.get("choice"), r.get("ticks")) for r in rows}
    if len(posted) != len(rows) or set(posted) - set(inv.obj.rows.values_list("row_number", flat=True)):
        raise ToolError("Duplicate or unknown row number.")

    def commit():
        try:
            saved = views.save_choices(
                inv.obj,
                user=inv.ctx.user,
                version=inv.params["version"],
                posted=posted,
                command=inv.params.get("command", "save"),
                bulk=inv.params.get("bulk", {}),
            )
        except (views.ForgedSelection, views.StaleVersion) as exc:
            raise ToolError(str(exc)) from exc
        inv.obj.refresh_from_db()
        return {"version": inv.obj.choices_version, "message": saved.message, "kept": saved.kept[:20]}

    return Plan({"batch": inv.obj.file_name, "rows": list(posted)}, commit)


@register_operation(
    "members.apply",
    "Apply reviewed member import choices. Rechecks lockout and record revisions.",
    BATCH,
    permission="view",
    fields={"pk": PK, "version": VERSION},
    routes=(IMPORT + "confirm",),
    conditional_finish_in_admin=True,
)
def apply(inv):
    ma = member_admin(inv, write=True)
    sections = views.review_sections(inv.obj)
    if sections["problems"]:
        raise ToolError(f"Resolve these review problems first: {sections['problems']}")
    inv.ctx.bind_rows(inv.obj.rows.all(), summary=sections["summary"])

    def commit():
        result = confirm_views.apply_batch(
            inv.obj.pk, user=inv.ctx.user, version=inv.params["version"], ctx=batch_context(ma, inv.request, inv.obj)
        )
        inv.obj.refresh_from_db()
        return {
            "status": result.status,
            "message": result.message,
            "outcomes": (inv.obj.summary or {}).get("outcomes", {}),
        }

    return Plan(confirmation(sections["summary"]), commit, finish_in_admin=bool(inv.obj.default_password_hash))


@register_operation(
    "members.discard",
    "Discard an unapplied import.",
    BATCH,
    permission="view",
    fields={"pk": PK, "version": VERSION},
    routes=(IMPORT + "discard",),
)
def discard(inv):
    member_admin(inv, write=True)
    return Plan({"batch": inv.obj.file_name}, lambda: {"discarded": confirm_views.discard_batch(inv.obj, inv.ctx.user)})
