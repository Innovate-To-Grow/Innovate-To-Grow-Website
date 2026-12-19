"""A connection with a live token, an MCP client for it and the dummy tools registered."""

from django.core.cache import cache
from django.test import TestCase

from apps.mcp_server.models import McpCallLog, McpConnection
from apps.mcp_server.tests.helpers import McpTestClient, make_admin, make_connection, make_token

from .tools import registered


class RunnerTestCase(TestCase):
    access_level = McpConnection.AccessLevel.FULL

    def setUp(self):
        cache.clear()
        self.owner = make_admin(first_name="Ada")
        self.connection = make_connection(self.owner, access_level=self.access_level)
        self.mcp = McpTestClient(make_token(self.connection))
        tools = registered()
        tools.__enter__()
        self.addCleanup(tools.__exit__, None, None, None)

    def last_call(self) -> McpCallLog:
        return McpCallLog.objects.latest("created_at")

    def first_name(self) -> str:
        self.owner.refresh_from_db()
        return self.owner.first_name
