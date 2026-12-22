import re
from dataclasses import replace
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib import admin
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import include, path

from apps.mcp_server.management.commands import mcp_admin_coverage as command
from apps.mcp_server.services.operations.framework.registry import OPERATIONS
from apps.mcp_server.services.operations.inventory import registry, report, templates
from apps.mcp_server.services.tools.core import READ
from apps.mcp_server.services.tools.core import registry as tools
from apps.projects.models import Semester


class InventoryTests(TestCase):
    def test_reproducible_coverage_report_and_drift(self):
        matrix_dir = command.MATRIX.parent
        with TemporaryDirectory() as folder, patch.object(command, "MATRIX", Path(folder) / "inventory.md"):
            output = StringIO()
            call_command("mcp_admin_coverage", "--write", stdout=output)
            self.assertIn("No uncovered paths", output.getvalue())
            matrix = command.MATRIX.read_text(encoding="utf-8")
            for value in (
                "authn.Member",
                "MicrosoftGraphMailboxScope",
                "manage",
                "Admin/credentials",
                "event_event_sheet_sync",
                "jobs.retry",
                "projects.import",
                "forms.answers",
                "signed-in",
            ):
                self.assertIn(value, matrix)
            call_command("mcp_admin_coverage", "--check", stdout=output)
            sources = re.findall(r"\]\((\.\./\.\./[^)]+\.py)\)", matrix)
            self.assertTrue(sources)
            for link in sources:
                with self.subTest(link=link):
                    self.assertTrue((matrix_dir / link).resolve().is_file())
            command.MATRIX.write_text("stale", encoding="utf-8")
            with self.assertRaisesMessage(CommandError, "capabilities changed"):
                call_command("mcp_admin_coverage", "--check", stdout=output)

    def test_new_admin_action_route_button_and_worker_need_real_paths(self):
        ma = admin.site._registry[Semester]
        urls = ma.get_urls()

        def callback(request):
            return self.fail("Audits must not invoke any target.")

        unseen = path("run/", include([path("now/", callback, name="example_run"), path("later/", callback)]))
        with (
            patch.object(ma, "get_urls", return_value=[unseen, *urls]),
            patch.object(ma, "get_actions", return_value={"unreviewed": (callback, "unreviewed", "New")}),
            patch.object(ma, "actions_submit_line", ("brand_new",), create=True),
            patch.object(registry, "registered_job_kinds", return_value=["example.worker"]),
        ):
            with self.assertRaises(CommandError) as caught:
                call_command("mcp_admin_coverage")
            for name in ("unreviewed", "example_run", "unnamed later/", "example.worker", "brand_new", "(missing)"):
                self.assertIn(name, str(caught.exception))

    def test_new_command_inside_registered_page_and_block_without_schema_are_uncovered(self):
        source = Path("sheet_sync.html")
        template = '<button name="action" value="review_create"></button><button name="action" value="erase"></button>'
        template += '<input type="submit" name="_send" value="now">'
        app = type("App", (), {"name": "apps.event", "label": "event", "path": "."})
        with (
            patch.object(templates.apps, "get_app_configs", return_value=[app]),
            patch.object(Path, "rglob", return_value=[source]),
            patch.object(Path, "read_text", return_value=template),
            patch.object(templates, "BLOCK_TYPE_CHOICES", [("new_block", "New block")]),
        ):
            buttons = list(templates.template_controls())
            rows = [*buttons, *templates.editor_controls()]
        self.assertIn("registration.sheet_layout", {button.path for button in buttons})
        self.assertEqual(
            {row.name for row in rows if not row.path}, {"sheet_sync action=erase", "sheet_sync _send=now", "new_block"}
        )
        gaps = report.gaps(rows)
        self.assertTrue(any("action=erase" in line for line in gaps))
        self.assertTrue(any("new_block" in line for line in gaps))

    def test_deleted_operations_mismatches_and_incorrect_annotations(self):
        rows = registry.inventory()
        self.assertEqual(report.gaps(rows), [])
        self.assertEqual({r.model for r in rows if r.kind == "model"}, {m._meta.label for m in admin.site._registry})
        filtered = [r for r in rows if r.kind not in {"button", "action", "page"}]
        with patch.dict(OPERATIONS), patch.dict(tools._TOOLS):
            del tools._TOOLS["whoami"]
            tool = tools._TOOLS["execute_admin_operation"]
            tools._TOOLS[tool.name] = replace(tool, preview=None)
            OPERATIONS["wrong"] = replace(OPERATIONS["projects.import"], model="not.installed", access=READ)
            with patch.object(type(tool), "annotations", return_value={"readOnlyHint": False}):
                errors = " ".join(report.gaps(filtered))
        for problem in (
            "Review read annotation",
            "Unavailable adapter",
            "Stale URL",
            "Stale action",
            "Stale button",
            "Invalid access annotation",
            "Approval missing",
            "Missing tool whoami",
        ):
            self.assertIn(problem, errors)
        self.assertIn("UNMAPPED", report.row_text(registry.Entry("button", "abc", "btn", "")))

    def test_singleton_inventory_does_not_depend_on_first_setup(self):
        from apps.core.models import SiteMaintenanceControl

        initial = registry.inventory()
        SiteMaintenanceControl.objects.get_or_create()
        self.assertEqual(initial, registry.inventory())

    def test_declared_but_unreachable_paths_fail_ci(self):
        from apps.mcp_server.services.operations.inventory import reachability

        rows = [
            registry.Entry("model", "projects.Semester", "view", "update_record"),
            registry.Entry("model", "projects.Semester", "delete", "get_record"),
            registry.Entry("action", "projects.Semester", "publish_selected", "run_admin_action"),
            registry.Entry("action", "projects.Semester", "export_data", "run_admin_action"),
            registry.Entry("list edit", "cms.HeaderLink", "sort_order", "cms.HeaderLink.list_edit"),
        ]
        with (
            patch.object(reachability, "split_actions", return_value=({}, {})),
            patch.object(reachability, "is_settable", return_value=False),
            patch.object(admin.site._registry[Semester], "has_change_permission", return_value=False),
            patch.object(type(OPERATIONS["projects.import"]), "allowed", return_value=False),
        ):
            errors = " ".join(reachability.unavailable(rows))
        for problem in (
            "Missing read capability",
            "Write routed to read tool",
            "Action withheld by MCP",
            "Changelist edit blocked",
            "Admin permission blocks adapter",
            "No export columns",
            "Unreachable grant",
        ):
            self.assertIn(problem, errors)

    def test_new_search_path_filter_and_inline_command_have_to_be_supported(self):
        from django import forms

        from .. import make_semester

        obj = make_semester()
        ma = admin.site._registry[type(obj)]
        req = registry.sample_request()
        inline = ma.get_inline_instances(req)[0]
        formset = inline.get_formset(req)
        with (
            patch.object(ma, "get_list_filter", return_value=("projects__title",)),
            patch.object(ma, "get_search_fields", return_value=("owner__password",)),
            patch.object(ma, "get_inline_instances", return_value=[inline]),
            patch.object(inline, "get_formset", return_value=formset),
            patch.dict(formset.form.base_fields, {"send_now": forms.BooleanField()}),
        ):
            missing = [row.name for row in registry.entries_for(type(obj), ma, req) if not row.path]
        self.assertIn("projects__title", missing)
        self.assertIn("owner__password", missing)
        self.assertTrue(any("send_now" in key for key in missing))

    def test_a_new_credential_operation_cannot_inherit_a_generic_handoff(self):
        name = "core.GmailApiProviderConfig.change"
        from django.apps import apps

        model = apps.get_model("core.GmailApiProviderConfig")
        with patch.dict(OPERATIONS):
            del OPERATIONS[name]
            self.assertEqual(registry.model_path(model, "change"), "")
            self.assertTrue(
                any(name in gap or "GmailApiProviderConfig change" in gap for gap in report.gaps(registry.inventory()))
            )
