"""Discover command buttons on shared pages, independently of the URL and ModelAdmin inventories."""

from html.parser import HTMLParser
from pathlib import Path

from django.apps import apps

from apps.cms.models import BLOCK_SCHEMAS, BLOCK_TYPE_CHOICES

from ..framework.registry import OPERATIONS
from .registry import Entry


class Buttons(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = set()

    def handle_starttag(self, tag, attrs):
        if tag not in {"input", "button", "select"}:
            return
        attrs = dict(attrs)
        name = attrs.get("name") or ""
        submits = tag == "button" or (attrs.get("type") or "").lower() in {"submit", "image"}
        if name in {"action", "command", "operation", "decision"} or (name and submits and name != "index"):
            self.items.add((name, attrs.get("value") or "*"))


def commands(values, path):
    return dict.fromkeys(values.split(), path)


def actions(name):
    return dict.fromkeys(OPERATIONS[name].schema["properties"]["action"]["enum"], name)


def controls():
    return {
        ("authn", "verify_by_code"): ("authn.ContactPhone", commands("send verify", "Admin/identity")),
        ("authn", "import_review"): (
            "authn.MemberImportBatch",
            {
                **commands("save skipall tickall", "members.choices"),
                "continue": "members.choices, members.review",
            },
        ),
        ("authn", "_import_bulk"): ("authn.MemberImportBatch", commands("bulk reset", "members.choices")),
        ("cms", "import_form"): ("cms.CMSPage", commands("dry_run execute", "cms.import")),
        ("cms", "merge"): ("cms.Sponsor", {"merge_selected": "sponsor.merge"}),
        # The action inventory resolves the individual model's export workflow.
        ("core", "export_columns"): ("AdminSite", {"export_data": "describe_admin_action"}),
        ("core", "login"): ("AdminSite", commands("remembered_code resend", "Admin/identity")),
        ("dynamic_forms", "delete_selected"): (
            "dynamic_forms.DynamicFormResponse",
            {
                "{{ action_name }}": "forms.delete_responses",
            },
        ),
        ("event", "winners_display"): ("event.CurrentProjectSchedule", {"save": "update_winners_display"}),
        ("event", "_sheet_sync_preview"): ("event.Event", {"review_adoption": "registration.sheet_layout"}),
        ("event", "sheet_sync"): (
            "event.Event",
            {
                **commands("check_connection preview", "registration.sheet_preview"),
                "sync_now": "sync_registration_sheet",
                "save_settings": "registration.sheet_settings",
                **commands("review_create review_rebuild", "registration.sheet_layout"),
                "confirm_{{ review.operation }}": "registration.sheet_layout",
            },
        ),
        ("helpdesk", "card"): ("helpdesk.HelpdeskSettings", actions("helpdesk.intake")),
        ("helpdesk", "resolve"): ("helpdesk.Ticket", {"resolve_tickets": "helpdesk.resolve"}),
        ("mail", "address_bulk"): ("mail.EmailCampaign", {"{{ action }}": "monitor.address_bulk"}),
        ("mail", "addresses"): ("mail.EmailCampaign", {"*": "monitor.address_bulk"}),
        ("mail", "_bounce_processing"): ("mail.EmailCampaign", actions("monitor.processing")),
        ("mcp_server", "approval"): ("mcp_server.McpApproval", commands("approve apply deny", "Admin/control")),
    }


def template_controls():
    declared = controls()
    for config in apps.get_app_configs():
        if not config.name.startswith("apps."):
            continue
        for source in (Path(config.path) / "templates" / "admin").rglob("*.html"):
            parser = Buttons()
            parser.feed(source.read_text(encoding="utf-8"))
            model, mappings = declared.get((config.label, source.stem), (config.label, {}))
            for key, value in parser.items:
                name = value.split(":{{", 1)[0]
                yield Entry("template", model, f"{source.stem} {key}={value}", mappings.get(name, ""))


def editor_controls():
    for key, _ in BLOCK_TYPE_CHOICES:
        schema = BLOCK_SCHEMAS.get(key)
        target = "cms_block_types, cms_insert_block, cms_update_block" if schema else ""
        yield Entry("block type", "cms.CMSPage", key, target)
    for command, path in [
        ("read page and blocks", "cms_get_page"),
        ("duplicate block with a new ID", "cms_insert_block"),
        ("reorder blocks", "cms_move_blocks"),
        ("replace all blocks", "cms_replace_blocks"),
        ("remove block", "cms_delete_block"),
        ("preview unsaved page", "cms.preview"),
        ("publish or unpublish", "cms_update_page"),
    ]:
        yield Entry("editor", "cms.CMSPage", command, path)
    for name, op in OPERATIONS.items():
        for field in ("action", "section"):
            for option in op.schema["properties"].get(field, {}).get("enum", []):
                yield Entry("workflow option", op.model, f"{name} {field}={option}", name)
