"""Keep staff status on the signed-in import review page even for historical workbooks."""

from apps.authn.admin.members.import_.summary_lines import LISTED_TITLES, confirm_lines
from apps.authn.services.members.import_.review.staging.batches import stored_analysis

from ...tools.core.approvals import APPROVER_NOTE
from ...tools.core.results import redact

PRIVATE = ("privileged_changes", "staff_changes")


def _choice(item):
    # This code is an allowlisted import category (e.g., R7), never a sign-in code.
    result = {key: item[key] for key in ("id", "code", "label", "enabled", "reason")}
    if "admin" in result["reason"].lower():
        result["reason"] = "Review this unavailable choice in I2G Admin."
    return result


def row_details(row):
    return {
        "row": row.row_number,
        "status": row.status,
        "conflict": row.conflict,
        "choice": row.choice,
        "ticks": row.ticks,
        "warnings": row.warnings,
        "values": redact({k: v for k, v in row.values.items() if k not in {"is_staff", "is_superuser"}}),
        "analysis": redact(row.analysis),
        "risky": {member: [_choice(item) for item in items] for member, items in stored_analysis(row).risky.items()},
        "outcome": row.outcome,
        "result_member": row.result_member_id,
    }


def public_summary(batch):
    summary = redact(batch.summary or {})
    for key in PRIVATE:
        summary.get("risky", {}).pop(key, None)
    return summary


def confirmation(summary):
    listed = dict(summary["listed"])
    notes = []
    for key in PRIVATE:
        if items := listed.pop(key, None):
            notes.append("\n".join([LISTED_TITLES[key], *items]))
    preview = confirm_lines({**summary, "listed": listed})
    if notes:
        preview[APPROVER_NOTE] = "\n".join(notes)
    return preview
