"""Simulate a public PKCE client with the ChatGPT metadata fixture. No network or live connection."""

import html
import re
from urllib.parse import parse_qs, urlsplit

from django.test import Client, TestCase, override_settings
from jsonschema import Draft202012Validator

from apps.mcp_server.services.oauth.urls import resource_url
from apps.mcp_server.services.protocol.instructions import server_info
from apps.mcp_server.tests.helpers import McpTestClient, make_admin
from apps.mcp_server.tests.oauth.support import CHATGPT_DOCUMENT, authorize_params, patch_fetch, pkce_pair
from apps.projects.models import Semester

CLIENT = CHATGPT_DOCUMENT["client_id"]
CALLBACK = CHATGPT_DOCUMENT["redirect_uris"][0]
ADD = {"model": "projects.Semester", "values": {"year": 2040, "season": 1, "is_published": False}}


@override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
class ChatGPTDiscoveryTests(TestCase):
    def setUp(self):
        self.enterContext(patch_fetch())
        self.owner = make_admin()
        self.browser = Client(enforce_csrf_checks=True)
        self.browser.force_login(self.owner)

    def consent(self, url, **form):
        page = self.browser.get(url)
        self.assertEqual(page.status_code, 200)
        return self.browser.post(
            url, {"decision": "approve", "csrfmiddlewaretoken": page.cookies["csrftoken"].value, **form}
        )

    def connect(self, level, **flags):
        verifier, challenge = pkce_pair()
        params = authorize_params(challenge, client_id=CLIENT, redirect_uri=CALLBACK, scope="mcp offline_access")
        url = self.client.get("/mcp/oauth/authorize", params)["Location"]
        response = self.consent(url, name="Test connection", access_level=level, duration="1h", **flags)
        self.assertEqual(response.status_code, 200)
        target = html.unescape(re.search(r'content="0;url=([^"]+)"', response.content.decode()).group(1))
        self.assertTrue(target.startswith(CALLBACK + "?"))
        query = parse_qs(urlsplit(target).query)
        self.assertEqual(query["state"], [params["state"]])
        result = self.client.post(
            "/mcp/oauth/token",
            {
                "grant_type": "authorization_code",
                "code": query["code"][0],
                "redirect_uri": CALLBACK,
                "client_id": CLIENT,
                "resource": resource_url(),
                "code_verifier": verifier,
            },
        )
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["scope"], "mcp")
        return result.json()

    def discover(self, pair, level):
        mcp = McpTestClient(pair["access_token"])
        params = {"protocolVersion": mcp.version, "clientInfo": {"name": "ChatGPT", "version": "test"}}
        info = mcp.post("initialize", params).json()["result"]
        self.assertEqual(info["serverInfo"], server_info())
        tools = mcp.post("tools/list").json()["result"]["tools"]
        grant, error = mcp.call_json("whoami")
        self.assertFalse(error)
        self.assertEqual(grant["admin_id"], str(self.owner.pk))
        self.assertEqual(grant["server"], info["serverInfo"])
        self.assertEqual(grant["access"], level)
        self.assertEqual(grant["oauth_scopes"], ["mcp"])
        self.assertEqual(grant["tools"], [tool["name"] for tool in tools])
        return mcp, {tool["name"]: tool["annotations"]["readOnlyHint"] for tool in tools}

    def test_every_grant_combination_reports_the_same_tools_as_the_server_matrix(self):
        for level, flags, count in (
            ("read", {}, 27),
            ("write", {}, 39),
            ("full", {}, 45),
            ("full", {"allow_delivery": "on"}, 50),
            ("full", {"allow_sheet_sync": "on"}, 49),
            ("full", {"allow_delivery": "on", "allow_sheet_sync": "on"}, 54),
        ):
            with self.subTest(level=level, flags=flags):
                _, tools = self.discover(self.connect(level, **flags), level)
                self.assertEqual(len(tools), count)
                self.assertEqual(sum(tools.values()), 27)
                self.assertEqual("run_admin_action" in tools, level != "read")
                self.assertEqual("cms_sync_news_feeds" in tools, level == "full")
                self.assertEqual("send_ticket_emails" in tools, "allow_delivery" in flags)
                self.assertEqual("sync_member_sheet" in tools, "allow_sheet_sync" in flags)

    def test_read_and_write_consent_with_same_resource_scope(self):
        reader, read = self.discover(self.connect("read"), "read")
        self.assertTrue(reader.call("create_record", ADD)["isError"])
        writer, write = self.discover(self.connect("write"), "write")
        self.assertTrue(all(read.values()))
        self.assertLess(read.keys(), write.keys())
        self.assertNotIn("create_record", read)
        self.assertFalse(write["create_record"])
        self.assertNotIn("execute_admin_operation", write)
        self.assertEqual(reader.post("tools/list").status_code, 401)
        review, error = writer.call_json("create_record", ADD)
        self.assertFalse(error)
        self.assertEqual(review["status"], "approval_required")
        self.assertFalse(Semester.objects.exists())
        approved = self.consent(urlsplit(review["approval_url"]).path, confirmation_word="approve")
        self.assertIn(approved.status_code, (200, 302))
        self.assertFalse(writer.call("create_record", ADD)["isError"])
        self.assertEqual(Semester.objects.get().year, 2040)

    def test_full_opt_ins_annotations_refresh_and_revocation(self):
        _, base = self.discover(self.connect("full"), "full")
        self.assertFalse(base["execute_admin_operation"])
        self.assertNotIn("send_email_campaign", base)
        self.assertNotIn("sync_project_schedule", base)
        tokens = self.connect("full", allow_delivery="on", allow_sheet_sync="on")
        client, full = self.discover(tokens, "full")
        self.assertLess(base.keys(), full.keys())
        for name in ("send_email_campaign", "send_sms_campaign", "sync_registration_sheet", "sync_project_schedule"):
            self.assertFalse(full[name])
        for tool in client.post("tools/list").json()["result"]["tools"]:
            with self.subTest(tool=tool["name"]):
                Draft202012Validator.check_schema(tool["inputSchema"])
        refreshed = self.client.post(
            "/mcp/oauth/token",
            {"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"], "client_id": CLIENT},
        ).json()
        rotated, refreshed_tools = self.discover(refreshed, "full")
        self.assertEqual(refreshed_tools, full)
        self.client.post("/mcp/oauth/revoke", {"token": refreshed["refresh_token"], "client_id": CLIENT})
        self.assertEqual(rotated.post("tools/list").status_code, 401)
