"""End-to-end workflow harness. Only tests simulate a signed-in operator's review."""

import base64
from urllib.parse import urlsplit

from django.contrib.messages import get_messages
from django.test import Client

from apps.mcp_server.admin.approval_view import confirmation_word
from apps.mcp_server.models import McpApproval
from apps.mcp_server.tests.helpers import decide

from .. import AdminToolTestCase

PREVIEW = "preview_admin_operation"
EXECUTE = "execute_admin_operation"
LIST = "list_admin_capabilities"
DESCRIBE = "describe_admin_capability"


def args(name, /, **params):
    return {"operation": name, "parameters": params}


def file(name, content):
    return {"filename": name, "content_base64": base64.b64encode(content).decode()}


class WorkflowTests(AdminToolTestCase):
    def submit(self, proposal, *, fail=False):
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.admin)
        approval = McpApproval.objects.get(pk=proposal["approval_id"])
        url = urlsplit(proposal["approval_url"]).path
        self.assertContains(browser.get(url), "Apply in I2G Admin")
        result = browser.post(
            url,
            {
                "decision": "apply",
                "confirmation_word": confirmation_word(approval),
                "csrfmiddlewaretoken": browser.cookies["csrftoken"].value,
            },
        )
        self.assertEqual(result.status_code, 302)
        notes = [str(msg) for msg in get_messages(result.wsgi_request)]
        status = self.inspect("approval.status", approval_id=str(approval.pk))
        if fail:
            self.assertEqual(status["status"], "expired", notes)
            return " ".join(notes)
        self.assertEqual(status["status"], "used", notes)
        self.assertEqual(status["execution"], "success")
        return status["receipt"]

    def finish(self, proposal, tool, arguments, *, fail=False):
        if proposal["preview"].get("finish_in_admin"):
            return self.submit(proposal, fail=fail)
        decide(proposal, self.admin)
        return (self.fails if fail else self.ok)(tool, arguments)

    def approved(self, tool, arguments):
        result = self.ok(tool, arguments)
        return result["preview"], self.finish(result, tool, arguments)

    def approved_fails(self, tool, arguments):
        return self.finish(self.ok(tool, arguments), tool, arguments, fail=True)

    def opt_in(self):
        self.connection.allow_delivery = True
        self.connection.allow_sheet_sync = True
        self.connection.save()

    def inspect(self, name, /, **params):
        return self.ok(PREVIEW, args(name, **params))

    def apply(self, name, /, **params):
        return self.approved(EXECUTE, args(name, **params))[1]

    def refused(self, name, /, **params):
        return self.fails(EXECUTE, args(name, **params))
