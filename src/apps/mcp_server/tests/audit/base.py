"""Calls with recorded changes, built the way tools build them (``ToolContext.begin_change`` / ``finish_change``),
on simple real models: semesters with their projects, and helpdesk assignment groups for many-to-many."""

from django.test import TestCase

from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.audit.snapshots import reload_rows, rows_for_delete
from apps.mcp_server.services.tools.core import ToolContext
from apps.mcp_server.tests.helpers import make_admin, make_connection
from apps.projects.models import Project, Semester


def new_call(connection, actor, *, tool="update_record", **extra):
    values = {
        "connection": connection,
        "actor": actor,
        "tool": tool,
        "status": McpCallLog.Status.SUCCESS,
        "reversibility": McpCallLog.Reversibility.FULL,
        **extra,
    }
    return McpCallLog.objects.create(**values)


class RollbackCase(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.connection = make_connection(self.admin)
        self.call = new_call(self.connection, self.admin)
        self.ctx = ToolContext(connection=self.connection, user=self.admin, request=None, call=self.call)

    def semester(self, year=2024):
        return Semester.objects.create(year=year, season=Semester.Season.FALL)

    def project(self, semester, title="Solar Cart"):
        return Project.objects.create(semester=semester, project_title=title)

    def record_create(self, *rows):
        pending = self.ctx.begin_change("create", rows[0]._meta.label_lower, [], object_pk=rows[0].pk)
        return self.ctx.finish_change(pending, list(rows), object_repr=str(rows[0]))

    def record_update(self, obj, mutate, extra_rows=()):
        rows = [obj, *extra_rows]
        pending = self.ctx.begin_change("update", obj._meta.label_lower, rows, object_pk=obj.pk, object_repr=obj)
        mutate(obj)
        return self.ctx.finish_change(pending, reload_rows(rows))

    def record_delete(self, obj):
        rows = rows_for_delete([obj])
        pending = self.ctx.begin_change("delete", obj._meta.label_lower, rows, object_pk=obj.pk, object_repr=obj)
        obj.delete()
        return self.ctx.finish_change(pending, [])
