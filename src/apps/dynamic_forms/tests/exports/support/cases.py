"""A test case with in-memory private storage, an owner holding every capability and readers for the files."""

import csv
import io
import zipfile

from django.core.cache import cache
from django.test import TestCase
from openpyxl import load_workbook

from apps.dynamic_forms.services.exports.jobs.execute import execute_export
from apps.dynamic_forms.services.exports.requests import request_export
from apps.dynamic_forms.tests.helpers import make_admin, make_form, question, use_in_memory_storage


def read_csv(content: bytes) -> list[list[str]]:
    assert content.startswith(b"\xef\xbb\xbf"), "CSV exports start with a UTF-8 byte order mark"
    return list(csv.reader(io.StringIO(content.decode("utf-8-sig"), newline="")))


def read_xlsx(content: bytes):
    return load_workbook(io.BytesIO(content))["Responses"]


def read_zip(content: bytes) -> zipfile.ZipFile:
    return zipfile.ZipFile(io.BytesIO(content))


class ExportTestCase(TestCase):
    """``self.owner`` owns ``self.form`` (all capabilities); files live in ``self.storage`` (in memory)."""

    items = None

    def setUp(self):
        cache.clear()
        self.storage = use_in_memory_storage(self)
        self.owner = make_admin(email="owner@example.com", first_name="Olive", last_name="Owner")
        items = self.items if self.items is not None else [question("q_title", "short_text", "Project title")]
        self.form = make_form(owner=self.owner, title="Project Proposal", items=items)

    def export(self, fmt="csv", scope="all", response_ids=None, actor=None, **kwargs):
        """Request an export (nothing runs: jobs are disabled and on-commit callbacks are not executed)."""
        return request_export(
            form=self.form, actor=actor or self.owner, fmt=fmt, scope=scope, response_ids=response_ids, **kwargs
        )

    def build(self, fmt="csv", **kwargs):
        """Request and build an export; returns ``(export, file bytes or None)``."""
        export = self.export(fmt, **kwargs)
        execute_export(export.pk)
        export.refresh_from_db()
        content = None
        if export.file:
            with export.file.open("rb") as handle:
                content = handle.read()
        return export, content
