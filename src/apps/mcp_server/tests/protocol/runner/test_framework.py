"""The tool framework's smaller parts: the registry, JSON-RPC errors, the context and the admin request bridge."""

from types import SimpleNamespace

from django.contrib import admin, messages
from django.contrib.contenttypes.models import ContentType
from django.http import QueryDict
from django.test import SimpleTestCase, TestCase, override_settings

from apps.authn.models import Member
from apps.mcp_server.services.protocol import jsonrpc
from apps.mcp_server.services.tools.core import PermissionDeniedError, ToolContext, ToolError, registry
from apps.mcp_server.services.tools.core.admin_request import (
    build_admin_request,
    collected_messages,
    model_admin_for,
    require_permission,
)
from apps.mcp_server.tests.helpers import make_admin

from .tools import ECHO, RENAME, registered


class RegistryTests(SimpleTestCase):
    def test_a_name_registers_once(self):
        with registered(ECHO):
            registry.register(ECHO)
            with self.assertRaisesMessage(ValueError, "MCP tool 'echo' is registered twice."):
                registry.register(RENAME.__class__(**{**RENAME.__dict__, "name": "echo"}))
            self.assertIs(registry.get_tool("echo"), ECHO)


class JsonRpcTests(SimpleTestCase):
    def test_an_error_carries_its_data_when_given(self):
        body = jsonrpc.error(3, jsonrpc.INTERNAL_ERROR, "Boom", {"why": "x"})
        self.assertEqual(body["error"], {"code": -32603, "message": "Boom", "data": {"why": "x"}})


class ContextTests(SimpleTestCase):
    def test_the_client_ip_is_the_calls(self):
        ctx = ToolContext(connection=None, user=None, request=None, call=SimpleNamespace(request_ip="10.0.0.1"))
        self.assertEqual(ctx.client_ip, "10.0.0.1")
        self.assertFalse(ctx.changed)


class AdminRequestTests(TestCase):
    def setUp(self):
        self.ctx = SimpleNamespace(user=make_admin(), client_ip=None)

    @override_settings(BACKEND_URL="https://api.example.edu")
    def test_the_request_acts_as_the_owner_on_the_issuer_host(self):
        request = build_admin_request(self.ctx, data={"name": "x", "tags": ["a", 2], "skip": None})

        self.assertEqual((request.method, request.user, request.path), ("POST", self.ctx.user, "/admin/"))
        self.assertEqual(request.META["HTTP_HOST"], "api.example.edu")
        self.assertEqual((request.META["wsgi.url_scheme"], request.META["HTTP_X_FORWARDED_PROTO"]), ("https", "https"))
        self.assertEqual(request.META["REMOTE_ADDR"], "127.0.0.1")
        self.assertEqual(request.POST.getlist("tags"), ["a", "2"])
        self.assertNotIn("skip", request.POST)
        self.assertIs(request.mcp_context, self.ctx)

    @override_settings(BACKEND_URL="http://localhost:8000")
    def test_a_plain_http_issuer_and_a_querydict_pass_through(self):
        data = QueryDict("a=1&a=2")
        self.ctx.client_ip = "10.1.1.1"

        request = build_admin_request(self.ctx, method="GET", data=data)

        self.assertIs(request.POST, data)
        self.assertNotIn("HTTP_X_FORWARDED_PROTO", request.META)
        self.assertEqual((request.META["SERVER_PORT"], request.META["REMOTE_ADDR"]), ("8000", "10.1.1.1"))

    def test_admin_messages_are_collected_for_the_result(self):
        request = build_admin_request(self.ctx)

        messages.success(request, "Saved.")
        messages.add_message(request, 99, "Odd level.")

        self.assertEqual(
            collected_messages(request),
            [{"level": "success", "message": "Saved."}, {"level": "info", "message": "Odd level."}],
        )
        self.assertEqual(list(request._messages), [])
        self.assertEqual(request._messages._store([], None), [])
        self.assertEqual(collected_messages(SimpleNamespace()), [])

    def test_only_registered_models_have_an_admin(self):
        self.assertIs(model_admin_for(Member), admin.site._registry[Member])
        with self.assertRaisesMessage(ToolError, "contenttypes.ContentType is not managed in I2G Admin."):
            model_admin_for(ContentType)

    def test_permissions_are_the_admins_own(self):
        model_admin = model_admin_for(Member)
        request = build_admin_request(self.ctx)
        for permission in ("view", "add", "change", "delete"):
            with self.subTest(permission=permission):
                require_permission(model_admin, request, permission, obj=self.ctx.user if permission != "add" else None)

        self.ctx.user = Member.objects.create_user(email="plain@example.com", password="pw-Plain-123!")
        with self.assertRaisesMessage(PermissionDeniedError, "I2G Admin does not allow you to change this user."):
            require_permission(model_admin, build_admin_request(self.ctx), "change")
