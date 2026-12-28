"""Turn an approval snapshot into escaped, labelled values. No submitted markup is rendered."""

import json
import re
from html.parser import HTMLParser

from apps.cms.models.content.layout.site_settings import default_design_tokens
from apps.core.admin.confirmation.post_data import is_sensitive_field
from apps.mcp_server.services.audit.display import HIDDEN, is_secret
from apps.mcp_server.services.tools.core.results import redacted_key

LABELS = {
    "pk": "Record ID",
    "operation": "Workflow ID",
    "sha256": "File checksum (SHA-256)",
    "id": "ID",
    "to": "To",
    "cc": "Cc",
    "bcc": "Bcc",
    "recipient_count": "Recipients",
    "would_delete": "Records to delete",
    "would_delete_total": "Total records to delete",
    "model_count": "Affected records by type",
    "route": "Page URL",
    "keep_previous_url_as_redirect": "Redirect the old URL",
    "body_html": "Message",
    "block_type": "Block type",
    "data_patch": "Fields to update",
    "inlines": "Related records",
    "is_active": "Active",
    "is_published": "Published",
    "pks": "Selected records",
    "columns": "Columns to export",
    "keep": "Sponsor to keep",
    "edits_public_rows": "Changes public records",
}


def label(name):
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(name)).replace("_", " ")
    text = re.sub(r"\b(id|url|sms|css|html)\b", lambda m: m[0].upper(), text, flags=re.IGNORECASE)
    return LABELS.get(name, text[:1].upper() + text[1:])


def record_target(preview):
    """Separate the object name from the generated Admin action, including older reviews."""
    action = preview.get("action")
    if not action:
        return next(iter(preview.get("would_delete", [])), "")
    model = label(preview.get("model", "").split(".")[-1])
    verb, _, rest = action.partition(" ")
    if verb in {"Create", "Change", "Delete"} and rest.casefold().startswith(model.casefold() + " "):
        name = rest[len(model) + 1 :]
        return "" if name.casefold() == model.casefold() else name
    return action


def public_fields(row):
    """The page header already explains publication. List the affected fields once in readable form."""
    if not isinstance(row, dict) or set(row) != {"reason", "fields"}:
        return ""
    if row["reason"] != "Publishes or edits content on the public site":
        return ""
    return ", ".join(label(name.removeprefix("token__").replace("__", "_")) for name in row["fields"])


def review_preview(tool, preview, redacted):
    """Show only the CMS form's known design tokens. Credentials containing 'token' stay hidden."""
    visible = redacted.copy()
    if tool == "update_record" and preview.get("model") == "cms.SiteSettings" and preview.get("design_changes"):
        design = preview["design_changes"]
        visible["design_changes"] = {
            f"{group}_{key}": design[name]
            for group, defaults in default_design_tokens().items()
            for key in defaults
            if (name := f"token__{group}__{key}") in design
        }
    return visible


def _sensitive(name):
    name = str(name)
    return is_secret(name) or is_sensitive_field(name) or redacted_key(name)


def clean(value):
    """Cover both nested arguments and change records with the field name next to the values."""
    if isinstance(value, list):
        return [clean(item) for item in value]
    if not isinstance(value, dict):
        return value
    sensitive = _sensitive(value.get("field", ""))
    return {
        name: HIDDEN if _sensitive(name) or (sensitive and name != "field") else clean(item)
        for name, item in value.items()
    }


class _MessageText(HTMLParser):
    """Display text and link destinations without fetching resources, following links or applying styles."""

    def __init__(self):
        super().__init__()
        self.parts = []
        self.links = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in {"p", "div", "li", "br", "tr", "td", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("\n")
        for name, url in attrs:
            if name in {"src", "href"} and url:
                self.links.append(url)


def form_notices(details, has_values):
    """Show safety warnings outside collapsible groups, including the ones from nested Admin forms."""
    notices = []
    if isinstance(details.get("warning"), str):
        notices.append(details.pop("warning"))
    review = details.pop("form_review", {})
    for source in (details, review):
        warnings = source.get("warnings")
        if isinstance(warnings, list) and all(isinstance(item, str) for item in warnings):
            notices.extend(source.pop("warnings"))
        if not source.get("changed_fields") or has_values:
            source.pop("changed_fields", None)
    if review:
        details["form_review"] = review
    return notices


def display_value(key, value):
    # Some form fields arrive as serialized objects. Apply the same masking and labels inside them.
    if isinstance(value, str) and value.lstrip().startswith(("{", "[")):
        try:
            return {"as_text": True, **_value(key, clean(json.loads(value)))}
        except ValueError:
            pass
        except RecursionError:
            return {"text": "Too many nested levels to review. Ask for a simpler request."}
    return _value(key, value)


def _value(key, value):
    if value is None:
        return {"text": "Not set"}
    if isinstance(value, bool):
        return {"text": "Yes" if value else "No"}
    if value == "" or value == [] or value == {}:
        return {"text": "Empty"}
    if key == "order" and isinstance(value, list) and all(isinstance(item, str) for item in value):
        return {"rows": field_rows(value), "ordered": True}
    if isinstance(value, list | dict):
        return {"rows": field_rows(value)}
    if key == "block_type":
        return {"text": label(value)}
    if key == "status" and value in {"draft", "published", "archived"}:
        return {"text": label(value)}
    if key in {"html", "body_html", "content_html", "html_body"} and isinstance(value, str):
        parser = _MessageText()
        try:
            parser.feed(value)
            parser.close()
        except (AssertionError, ValueError):
            return {"text": value}
        text = "".join(parser.parts).strip() or "No visible text. Check the HTML source."
        return {"text": text, "source": value, "links": parser.links}
    return {"text": str(value)}


def field_rows(values):
    """Keep nested structure and order. Only long lists start collapsed, with a count and all entries available."""
    numbered = isinstance(values, list)
    items = enumerate(values, 1) if numbered else values.items()
    rows = []
    for name, value in items:
        title = f"#{name}" if numbered else label(name)
        if numbered and isinstance(value, dict) and isinstance(value.get("block_type"), str):
            title += " · " + label(value["block_type"])
            value = {key: item for key, item in value.items() if key != "block_type"}
            if isinstance(value.get("data"), dict) and not value["data"].keys() & value.keys():
                data = value.pop("data")
                value.update(data)
        if name == "body_html" and "subject" not in values:
            title = "Content"
        if name == "inlines" and isinstance(value, dict):
            short = {key.split(".")[-1]: rows for key, rows in value.items()}
            if len(short) == len(value):
                value = short
        if numbered and isinstance(value, dict) and set(value) == {"values"}:
            value = value["values"]
        row = {"label": title, **display_value(name, value)}
        if isinstance(value, list) and value:
            row.update(count=len(value), fold=len(value) > 5 and name not in {"warnings", "errors"})
        rows.append(row)
    return rows
