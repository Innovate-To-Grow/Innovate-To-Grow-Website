"""What the MCP call log shows of a call: its arguments and its changes, with secrets hidden.

Snapshots are full rows, so a change to a member or a credential holds password hashes, API keys and tokens. Every
field and argument whose name looks secret (the safe_orm rule: ``SENSITIVE_FIELD_RE`` or ``DENIED_FIELD_NAMES``) is
shown as hidden, never its value, and nothing here is offered for download.
"""

import json

from apps.core.services.db_tools.safe_orm.constants import DENIED_FIELD_NAMES, SENSITIVE_FIELD_RE

from .conflicts import after_records, record_key, unchanged_keys
from .policies import DEACTIVATE_ON_REMOVE

HIDDEN = "(hidden)"
MAX_VALUE_CHARS = 300


def is_secret(name) -> bool:
    return str(name) in DENIED_FIELD_NAMES or bool(SENSITIVE_FIELD_RE.search(str(name)))


def redact(value):
    """``value`` with the value of every secret-looking key replaced, at any depth."""
    if isinstance(value, dict):
        return {key: HIDDEN if is_secret(key) else redact(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def show(value) -> str:
    if value is None:
        return "—"
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return text if len(text) <= MAX_VALUE_CHARS else text[:MAX_VALUE_CHARS] + "…"


def pretty_json(value) -> str:
    return json.dumps(redact(value), indent=2, sort_keys=True, default=str)


def _field_rows(before: dict | None, after: dict | None) -> list[dict]:
    before_fields, after_fields = (before or {}).get("fields", {}), (after or {}).get("fields", {})
    rows = []
    for name in sorted(set(before_fields) | set(after_fields)):
        old, new = before_fields.get(name), after_fields.get(name)
        if before is not None and after is not None and old == new:
            continue
        secret = is_secret(name)
        rows.append(
            {"name": name, "before": _cell(before, secret, old), "after": _cell(after, secret, new), "secret": secret}
        )
    return rows


def _cell(record, secret: bool, value) -> str:
    if record is None:
        return ""
    return HIDDEN if secret else show(value)


def describe_change(change) -> list[dict]:
    """One entry per row ``change`` touched: created / updated / deleted and its field-level diff."""
    before = {record_key(record): record for record in change.before}
    after = {record_key(record): record for record in after_records(change)}
    keys = list(after) + [key for key in before if key not in after]
    rows = []
    for key in keys:
        old, new = before.get(key), after.get(key)
        action = "created" if old is None else "deleted" if new is None else "updated"
        rows.append({"model": key[0], "pk": key[1], "action": action, "fields": _field_rows(old, new)})
    return rows


def rollback_plan(changes) -> list[dict]:
    """What a rollback of ``changes`` (newest first) would do to each row, without field values. Rows a change left as
    they were are not listed: the rollback does not write them (``unchanged_keys``)."""
    plan = []
    for change in changes:
        unchanged = unchanged_keys(change)
        for row in describe_change(change):
            if (row["model"], row["pk"]) in unchanged:
                continue
            undo = {"created": "remove", "deleted": "recreate", "updated": "restore"}[row["action"]]
            if undo == "remove" and row["model"] in DEACTIVATE_ON_REMOVE:
                undo = "deactivate"
            main = row["pk"] == change.object_pk
            plan.append(
                {"model": row["model"], "pk": row["pk"], "undo": undo, "object": change.object_repr if main else ""}
            )
    return plan
