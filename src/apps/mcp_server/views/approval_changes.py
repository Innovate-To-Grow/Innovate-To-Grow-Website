"""Organize the stored MCP review. Unknown workflows still show their preview and submitted fields in full."""

from .approval_fields import display_value, field_rows, form_notices, label, public_fields

CAMPAIGNS = {
    "send_email_campaign": "admin:mail_emailcampaign_change",
    "send_sms_campaign": "admin:mail_smscampaign_change",
}
RECORDS = {"create_record", "update_record", "delete_record"}
TECHNICAL = {
    "review_revision",
    "revision",
    "expected_updated_at",
    "ordinary_save",
    "finish_in_admin",
    "operation",
    "confirmation_phrase",
    "typed",
    "review_in_admin",
    "content_base64",
    "sha256",
}


def _edits(details, private):
    """Unify gate changes (a list or a mapping) with pre-save values captured by the Admin form."""
    changes = details.get("changes")
    edits = {}
    if isinstance(changes, dict):
        edits = {k: v for k, v in changes.items() if isinstance(v, dict) and {"from", "to"} <= v.keys()}
        details["changes"] = {key: value for key, value in changes.items() if key not in edits}
    if isinstance(changes, list):
        remaining = []
        for row in changes:
            if isinstance(row, dict) and isinstance(row.get("field"), str) and {"from", "to"} <= row.keys():
                edits[row["field"]] = row
            elif names := public_fields(row):
                details["public_fields"] = names
            else:
                remaining.append(row)
        details["changes"] = remaining
    if details.get("changes") in ([], {}):
        del details["changes"]
    edits.update({k: v for k, v in private.get("edits", {}).items() if isinstance(v, dict)})
    return edits


def _page(tool, details, proposed, private):
    page = details.pop("page", None) or private.get("page", {})
    if tool == "cms_create_page":
        page = {key: proposed.pop(key, details.get(key)) for key in ("title", "route")}
        page["status"] = proposed.pop("status", "draft")
        page["slug"] = proposed.pop("slug", "")
    if not page:
        return {}
    for key in ("route", "title", "fields", "model"):
        details.pop(key, None)
    if tool in {"cms_create_page", "cms_update_page", "cms_delete_page"}:
        details.pop("action", None)
        details.pop("changed_fields", None)
    return {key: page[key] for key in ("title", "route", "status", "slug") if key in page}


def _block_changes(details, proposed, private, edits):
    if "order" in edits:
        edits["order"]["label"] = "Block order (original block numbers)"
        proposed.pop("order", None)
        details.pop("changes", None)
    if "block" not in private:
        return []
    block = private["block"].copy()
    proposed.pop("block_id", None)
    details.pop("changes", None)
    if "admin_label" in proposed:
        edits["admin_label"] = {"from": block.pop("admin_label"), "to": proposed.pop("admin_label")}
    details["block"] = {k: v for k, v in block.items() if v != ""}
    old = private.get("previous", {})
    field = "data" if "data" in proposed else "data_patch"
    if not isinstance(old, dict) or not isinstance(proposed.get(field), dict):
        return []
    new = proposed.pop(field)
    return [
        {
            "name": "Block content" if key == "body_html" else label(key),
            "before": display_value(key, old[key]) if key in old else {"text": "Not present"},
            "after": display_value(key, new[key]) if key in new else {"text": "Removed"},
        }
        for key in dict.fromkeys([*old, *new])
        if key not in old or key not in new or old[key] != new[key]
    ]


def _campaign(details, private, notices):
    for key in ("campaign_id", "action", "last_changed", "channel"):
        details.pop(key, None)
    if "message" not in private and "body_html" not in private:
        notices.append("This older request has only an excerpt. Check the entire draft in Admin before approving.")
        return {}
    details.pop("content", None)
    details.pop("content_truncated", None)
    return {key: private[key] for key in ("subject", "message", "body_html") if key in private}


def _proposed(tool, arguments, details, edits):
    values = arguments.get("parameters", {}) if tool == "execute_admin_operation" else arguments
    proposed = {k: v for k, v in values.items() if k not in TECHNICAL and (k not in details or details[k] != v)}
    key = "fields" if tool == "cms_update_page" else "values"
    if isinstance(proposed.get(key), dict):
        unmatched = {k: v for k, v in proposed.pop(key).items() if k not in edits}
        if unmatched.keys() & proposed.keys():
            proposed[key] = unmatched
        else:
            proposed.update(unmatched)
    return proposed


def _section(title, fields):
    return {"title": title, "rows": field_rows(fields)}


def _record(details, proposed, notices):
    details.pop("action", None)
    if details.get("design_changes"):
        for key in list(proposed):
            if key.startswith("token__"):
                proposed.pop(key)
    for name in ("pk", "clear", "inlines", "inline_changes", "uploads"):
        if not details.get(name):
            details.pop(name, None)
    if details.get("member"):
        details.pop("pk", None)
    if details.get("parent") == details.get("pk"):
        details.pop("parent", None)
    if details.get("would_delete_total", 0) > len(details.get("would_delete", [])):
        notices.append("Only part of the deletion list is shown. Check the total and the counts by type.")


def _admin(tool, operation, details, proposed, notices):
    """Avoid repeating the action title or references already identified by a human-readable name."""
    if tool in RECORDS | {"run_admin_action"}:
        _record(details, proposed, notices)
    if tool in {"run_admin_action", "execute_admin_operation"}:
        details.pop("description", None)
    if tool in RECORDS | {"execute_admin_operation", "run_admin_action"}:
        details.pop("model", None)
        if details.get("pk") is None:
            details.pop("pk", None)
    if tool == "run_admin_action" and details.get("records"):
        proposed.pop("pks", None)
    if operation == "member.access" and details.get("request"):
        proposed.pop("admin", None)
        details.pop("request")
    if operation == "sponsor.merge" and details.get("sponsors") and details.get("keep"):
        proposed.pop("pks", None)
        proposed.pop("target", None)


def organize(tool, preview, arguments, private):
    """Keep technical metadata in the disclosure and effects, warnings and concrete values in the review."""
    details = {k: v for k, v in preview.items() if k not in TECHNICAL}
    edits = _edits(details, private)
    proposed = _proposed(tool, arguments, details, edits)
    sections, comparisons = [], []
    notices = form_notices(details, bool(edits or proposed))
    _admin(tool, preview.get("operation"), details, proposed, notices)
    if tool.startswith("cms_"):
        comparisons = _block_changes(details, proposed, private, edits)
        page = _page(tool, details, proposed, private)
        if page:
            sections.append(_section("Page", {k: v for k, v in page.items() if k not in edits}))
            proposed.pop("page_id", None)
            for name in {"slug", "route"}.difference(arguments.get("fields", {})):
                proposed.pop(name, None)
    if tool in CAMPAIGNS:
        message = _campaign(details, private, notices)
        keys = ("name", "audience", "recipient_count", "skipped")
        details = {key: details[key] for key in keys if key in details} | details
        sections.append(_section("Delivery", details))
        sections.append(_section("Draft message", message))
    else:
        sections.append(_section("What’s affected", details))
    sections.append(_section("Proposed content" if tool.startswith("cms_") else "Submitted values", proposed))
    comparisons += [
        {
            "name": label(name) if name == "route" else pair.get("label") or label(name),
            "before": display_value(name, pair["from"]),
            "after": display_value(name, pair["to"]),
        }
        for name, pair in edits.items()
    ]
    return {
        "sections": [section for section in sections if section["rows"]],
        "notices": notices,
        "comparisons": comparisons,
    }
