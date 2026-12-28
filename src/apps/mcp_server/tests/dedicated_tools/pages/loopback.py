"""OAuth and browser requests to the disposable Django live server. Never follow an external callback."""

from urllib.parse import parse_qs, urlsplit

import httpx
from bs4 import BeautifulSoup
from django.conf import settings
from django.test import Client

from apps.mcp_server.admin.approval_view import confirmation_word
from apps.mcp_server.models import McpApproval
from apps.mcp_server.services.oauth.urls import resource_url
from apps.mcp_server.tests.helpers import McpTestClient, make_admin
from apps.mcp_server.tests.oauth.support import CHATGPT_DOCUMENT, authorize_params, pkce_pair

CLIENT = CHATGPT_DOCUMENT["client_id"]
CALLBACK = CHATGPT_DOCUMENT["redirect_uris"][0]


class Loopback:
    """An isolated HTTP session, also usable as the transport for the project's McpTestClient."""

    def __init__(self, case, *, owner=None):
        self.case = case
        self.root = case.live_server_url
        case.assertTrue(self.root.startswith("http://127.0.0.1:"))
        self.session = case.enterContext(httpx.Client(trust_env=False, follow_redirects=False, timeout=16))
        if owner:
            setup = Client(enforce_csrf_checks=True)
            setup.force_login(owner)
            name = settings.SESSION_COOKIE_NAME
            self.session.cookies.set(name, setup.cookies[name].value, domain="127.0.0.1")

    def request(self, method, path, **kwargs):
        url = self.root + path if path.startswith("/") else path
        self.case.assertTrue(url.startswith(self.root + "/"), "Refusing to leave the test server")
        return self.session.request(method, url, **kwargs)

    def get(self, path):
        response = self.request("GET", path)
        self.case.assertEqual(response.status_code, 200)
        return BeautifulSoup(response.content, "html.parser")

    def submit(self, path, **fields):
        fields["csrfmiddlewaretoken"] = self.session.cookies[settings.CSRF_COOKIE_NAME]
        return self.request("POST", path, data=fields)

    def post(self, path, data, content_type, **headers):
        http_headers = {k.removeprefix("HTTP_").replace("_", "-"): v for k, v in headers.items()}
        return self.request("POST", path, content=data.encode(), headers={"Content-Type": content_type, **http_headers})

    def approve(self, proposal):
        self.case.assertEqual(proposal["status"], "approval_required")
        approval = McpApproval.objects.get(pk=proposal["approval_id"])
        url = proposal["approval_url"]
        self.get(url)
        response = self.submit(url, decision="approve", confirmation_word=confirmation_word(approval))
        self.case.assertIn(response.status_code, (200, 302))
        approval.refresh_from_db()
        self.case.assertEqual(approval.status, "approved")


def connect(case, level):
    """Issue a real OAuth token with PKCE and browser consent, then initialize MCP over loopback."""
    browser = Loopback(case, owner=make_admin(f"{level}@example.org"))
    client = Loopback(case)
    discovery = client.request("GET", "/.well-known/oauth-authorization-server").json()
    case.assertEqual(discovery["issuer"], case.live_server_url)
    verifier, challenge = pkce_pair()
    auth = authorize_params(challenge, client_id=CLIENT, redirect_uri=CALLBACK, scope="mcp offline_access")
    start = client.request("GET", "/mcp/oauth/authorize", params=auth)
    case.assertIn(start.status_code, (302, 303))
    prompt = start.headers["Location"]
    browser.get(prompt)
    consent = browser.submit(prompt, decision="approve", name=f"Loopback {level}", access_level=level, duration="1h")
    case.assertEqual(consent.status_code, 200)
    meta = BeautifulSoup(consent.content, "html.parser").select_one('meta[http-equiv="refresh"]')
    target = meta["content"].removeprefix("0;url=")
    case.assertTrue(target.startswith(CALLBACK + "?"))
    query = parse_qs(urlsplit(target).query)
    case.assertEqual(query["state"], [auth["state"]])
    token = client.request(
        "POST",
        "/mcp/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": query["code"][0],
            "redirect_uri": CALLBACK,
            "client_id": CLIENT,
            "resource": resource_url(),
            "code_verifier": verifier,
        },
    )
    case.assertEqual(token.status_code, 200)
    mcp = McpTestClient(token.json()["access_token"])
    mcp.client = client
    init = mcp.post(
        "initialize",
        {"protocolVersion": mcp.version, "clientInfo": {"name": "Page tests", "version": "1"}, "capabilities": {}},
    )
    case.assertIn("serverInfo", init.json()["result"])
    case.assertEqual(mcp.post("notifications/initialized", notification=True).status_code, 202)
    tools = mcp.post("tools/list").json()["result"]["tools"]
    case.assertIn("cms_get_page", {tool["name"] for tool in tools})
    case.assertEqual(case.ok(mcp, "whoami")["access"], level)
    return mcp, browser
