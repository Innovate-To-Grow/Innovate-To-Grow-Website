"""Exercise both file formats for each registered column picker, including the browser download checks."""

import json
from io import BytesIO
from urllib.parse import urlsplit

from django.apps import apps
from django.contrib import admin
from django.core.cache import cache
from django.db import transaction
from django.test import Client, RequestFactory
from openpyxl import load_workbook

from apps.mcp_server.services.operations.files.exports import exportable
from apps.mcp_server.services.operations.inventory.registry import inventory
from apps.mcp_server.tests.helpers import make_admin

from .. import make_project, make_semester
from ..workflows import DESCRIBE, WorkflowTests


def contents(response, fmt):
    if fmt == "json":
        return json.loads(response.content)
    workbook = load_workbook(BytesIO(response.content), read_only=True)
    return {sheet.title: list(sheet.values) for sheet in workbook.worksheets}


class RegisteredExportTests(WorkflowTests):
    def test_each_export_uses_the_registered_action_and_preserves_column_choices(self):
        self.opt_in()
        self.client.force_login(self.admin)
        other = Client()
        other.force_login(make_admin("different@example.org"))
        make_project(make_semester())
        targets = [r for r in inventory() if r.kind == "action" and r.name == "export_data"]
        self.assertTrue(targets)
        for target in targets:
            if target.path == "Admin/assistant-logs":
                self.assertIn("Unknown operation", self.fails(DESCRIBE, {"operation": target.model + ".export"}))
                continue
            ma = admin.site._registry[apps.get_model(target.model)]
            for fmt in ("json", "xlsx"):
                with self.subTest(label=target.model, fmt=fmt), transaction.atomic():
                    cache.clear()
                    details = self.ok(DESCRIBE, {"operation": target.path})
                    columns = details["parameters"]["properties"]["columns"]["items"]["enum"]
                    self.assertEqual(columns, exportable(ma))
                    selection = columns[::2]
                    self.assertTrue(selection)
                    request = RequestFactory().post(
                        "/admin/",
                        {
                            "action": "export_data",
                            "export_confirm": "1",
                            "export_fields": selection,
                            "export_format": fmt,
                        },
                    )
                    request.user = self.admin
                    action = ma.get_actions(request)["export_data"][0]
                    baseline = action(ma, request, ma.get_queryset(request).order_by("pk"))
                    link = self.apply(target.path, all=True, format=fmt, columns=selection)
                    path = urlsplit(link["admin_url"]).path
                    self.assertEqual(other.get(path).status_code, 404)
                    actual = self.client.get(path)
                    self.assertEqual(actual.status_code, 200)
                    self.assertIn("no-store", actual["Cache-Control"])
                    self.assertEqual(actual["Content-Type"], baseline["Content-Type"])
                    result = contents(actual, fmt)
                    self.assertEqual(result, contents(baseline, fmt))
                    if fmt == "xlsx":
                        self.assertTrue(all(0 < len(title) <= 31 for title in result))
                    transaction.set_rollback(True)
