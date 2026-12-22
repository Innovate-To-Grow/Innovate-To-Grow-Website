"""Replay a browser selection, rewind its effects, then compare with an approved MCP call."""

from django.contrib.messages import get_messages
from django.core.cache import cache
from django.db import transaction
from django.test import override_settings

from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.operations.inventory.registry import action_path

from ..paired.browser import url
from ..workflows import EXECUTE, WorkflowTests, args


def selection(action, *objs):
    model = type(objs[0])
    pks = [str(obj.pk) for obj in objs]
    path = action_path(model, action)
    if path == "run_admin_action":
        return path, {"model": model._meta.label, "pks": pks, "action": action}
    return EXECUTE, args(path, pks=pks)


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
def post_selection(client, action, objs):
    filters = {"helpdesk.Ticket": "?mail=all&status=any", "helpdesk.IngestRecord": "?state=all"}
    page = url(type(objs[0]), "changelist") + filters.get(objs[0]._meta.label, "")
    response = client.post(
        page,
        {
            "action": action,
            "_selected_action": [str(obj.pk) for obj in objs],
            "post": "yes",
            "index": "0",
        },
    )
    notes = list(get_messages(response.wsgi_request))
    if response.status_code != 302:
        raise AssertionError(f"Admin action {action} got HTTP {response.status_code}. {notes}")


class ActionCase(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)
        self.opt_in()

    def compare(self, action, read, *objs):
        with transaction.atomic():
            post_selection(self.client, action, objs)
            expected = read()
            transaction.set_rollback(True)
        cache.clear()
        tool, params = selection(action, *objs)
        if action == "duplicate_campaigns_action":
            first, result = {}, self.ok(tool, params)
        else:
            first, result = self.approved(tool, params)
        self.assertEqual(read(), expected)
        self.assertTrue(McpCallLog.objects.filter(connection=self.connection, tool=tool, status="success").exists())
        return first, result
