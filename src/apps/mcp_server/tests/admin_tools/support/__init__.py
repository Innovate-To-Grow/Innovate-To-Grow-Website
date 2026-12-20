"""A TestCase that calls the generic admin tools end to end: JSON-RPC to /mcp, through the runner, as an Admin."""

from django.core.cache import cache
from django.test import TestCase

from apps.mcp_server.tests.helpers import McpTestClient, decide, make_admin, make_connection, make_token
from apps.projects.models import Project, Semester


class AdminToolTestCase(TestCase):
    access_level = "full"

    def setUp(self):
        cache.clear()
        self.admin = make_admin()
        self.connection = make_connection(self.admin, access_level=self.access_level)
        self.mcp = McpTestClient(make_token(self.connection))

    def ok(self, tool: str, arguments: dict | None = None):
        data, is_error = self.mcp.call_json(tool, arguments)
        self.assertFalse(is_error, data)
        return data

    def fails(self, tool: str, arguments: dict | None = None) -> str:
        data, is_error = self.mcp.call_json(tool, arguments)
        self.assertTrue(is_error, data)
        return data

    def grant(self, access_level: str):
        self.connection.access_level = access_level
        self.connection.save(update_fields=["access_level"])

    def approved(self, tool: str, arguments: dict):
        """Request, let an Admin approve, then make the same call; returns ``(preview, result)``."""
        first = self.ok(tool, arguments)
        decide(first, self.admin)
        return first["preview"], self.ok(tool, arguments)

    def approved_fails(self, tool: str, arguments: dict) -> str:
        """The request is approved but the approved call is refused; returns the refusal."""
        decide(self.ok(tool, arguments), self.admin)
        return self.fails(tool, arguments)


def make_semester(year=2025, season=Semester.Season.FALL, **extra) -> Semester:
    return Semester.objects.create(year=year, season=season, **extra)


def make_project(semester, title="Smart irrigation", **extra) -> Project:
    return Project.objects.create(semester=semester, project_title=title, **extra)
