"""Compare the effective Django Admin registry with MCP tools, adapters and documented browser continuations."""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.mcp_server.services.operations.inventory.registry import inventory
from apps.mcp_server.services.operations.inventory.report import gaps, render

MATRIX = Path(__file__).resolve().parents[5] / "docs" / "operations" / "mcp-admin-capabilities.md"


class Command(BaseCommand):
    help = "Audit registered ModelAdmins, inlines, actions, list editing, pages and MCP paths."

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--write", action="store_true", help="Refresh the checked-in capability matrix.")
        group.add_argument("--check", action="store_true", help="Fail on missing coverage or matrix drift.")

    def handle(self, *args, **options):
        with transaction.atomic():
            rows = inventory()
            errors = gaps(rows)
            output = render(rows)
            transaction.set_rollback(True)
        if errors:
            raise CommandError("\n".join(errors))
        if options["write"]:
            MATRIX.write_text(output, encoding="utf-8", newline="\n")
        if options["check"] and (not MATRIX.exists() or MATRIX.read_text(encoding="utf-8") != output):
            raise CommandError("Admin capabilities changed. Review coverage and run mcp_admin_coverage --write.")
        self.stdout.write(self.style.SUCCESS(f"Checked {len(rows)} Admin operations. No uncovered paths."))
