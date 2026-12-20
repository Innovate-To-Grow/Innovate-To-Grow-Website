import html
import re
import uuid
from datetime import timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.contrib.admin.models import ADDITION, LogEntry
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.authn.models import Member
from apps.mcp_server.models import McpAuthorizationCode, McpConnection
from apps.mcp_server.models.secrets import hash_secret
from apps.mcp_server.services.oauth.urls import issuer
from apps.mcp_server.tests.helpers import make_admin
from apps.mcp_server.tests.oauth.support import CLAUDE_REDIRECT, make_request

APPROVE = {"decision": "approve", "name": "My Claude", "access_level": "read", "duration": "8h"}


def continue_url(response) -> str:
    match = re.search(r'http-equiv="refresh" content="0;url=([^"]+)"', response.content.decode())
    return html.unescape(match.group(1))


class ConsentGetTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.authorization = make_request()
        self.url = reverse("mcp_server:consent", args=[self.authorization.pk])

    def test_anonymous_is_sent_to_admin_login_and_back(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f"/admin/login/?next={self.url}", fetch_redirect_response=False)

    def test_non_admin_is_sent_to_login(self):
        member = Member.objects.create_user(password="pw-Member-123!", is_active=True, is_staff=False)
        self.client.force_login(member)
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_admin_sees_the_form(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "mcp_server/oauth/consent.html")
        self.assertContains(response, "claude.ai")
        self.assertContains(response, "csrfmiddlewaretoken")
        self.assertContains(response, 'type="checkbox" name="allow_delivery"')
        self.assertContains(response, "registration sheet sync")
        self.assertContains(response, "MCP Connections")
        form = response.context["form"]
        self.assertTrue(form.initial["name"].startswith("Claude – "))
        self.assertEqual(form.fields["access_level"].initial, "read")  # the narrowest level unless the Admin widens it
        self.assertContains(response, 'id="consent-levels"')
        self.assertEqual(form.fields["duration"].initial, "24h")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertNotIn("<script", response.content.decode())
        # A no-referrer page makes Chrome post the form with "Origin: null", which Django's CSRF check refuses.
        self.assertContains(response, '<meta name="referrer" content="same-origin">')
        self.assertNotContains(response, 'content="no-referrer"')

    def test_unknown_request_is_404(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("mcp_server:consent", args=[uuid.uuid4()]))
        self.assertEqual(response.status_code, 404)

    def test_expired_or_answered_request_is_an_error_page(self):
        self.client.force_login(self.admin)
        expired = make_request(expires_at=timezone.now() - timedelta(seconds=1))
        answered = make_request()
        answered.try_complete()
        for authorization in (expired, answered):
            response = self.client.get(reverse("mcp_server:consent", args=[authorization.pk]))
            self.assertEqual(response.status_code, 400)
            self.assertTemplateUsed(response, "mcp_server/oauth/error.html")


class ConsentPostTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.authorization = make_request()
        self.url = reverse("mcp_server:consent", args=[self.authorization.pk])
        self.client.force_login(self.admin)

    def test_delivery_requires_explicit_opt_in_and_full_access(self):
        response = self.client.post(self.url, {**APPROVE, "allow_delivery": "on"})
        self.assertContains(response, "Choose full access", status_code=400)
        self.assertFalse(McpConnection.objects.exists())
        response = self.client.post(self.url, {**APPROVE, "access_level": "full", "allow_delivery": "on"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(McpConnection.objects.get().allow_delivery)

    def test_full_access_alone_does_not_grant_delivery(self):
        self.client.post(self.url, {**APPROVE, "access_level": "full"})
        self.assertFalse(McpConnection.objects.get().allow_delivery)

    def test_approve_creates_the_connection_and_returns_a_code(self):
        before = timezone.now()
        response = self.client.post(self.url, APPROVE, HTTP_USER_AGENT="Browser/1.0", REMOTE_ADDR="10.1.2.3")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Referrer-Policy"], "no-referrer")
        self.assertIn("no-store", response["Cache-Control"])
        target = urlsplit(continue_url(response))
        self.assertEqual(f"{target.scheme}://{target.netloc}{target.path}", CLAUDE_REDIRECT)
        query = {key: values[0] for key, values in parse_qs(target.query).items()}
        self.assertEqual((query["state"], query["iss"]), ("xyz", issuer()))
        self.assertContains(response, 'rel="noreferrer"')

        connection = McpConnection.objects.get()
        self.assertEqual(
            (connection.name, connection.owner, connection.access_level), ("My Claude", self.admin, "read")
        )
        self.assertEqual(connection.client_id, self.authorization.client_id)
        self.assertEqual(connection.user_agent, "Browser/1.0")
        self.assertEqual(connection.created_ip, "10.1.2.3")
        self.assertAlmostEqual(
            (connection.expires_at - before).total_seconds(), timedelta(hours=8).total_seconds(), delta=30
        )
        code = McpAuthorizationCode.objects.get(code_hash=hash_secret(query["code"]))
        self.assertEqual((code.connection, code.member), (connection, self.admin))
        self.assertTrue(query["code"].startswith("i2gmcp_ac_"))
        entry = LogEntry.objects.get(object_id=str(connection.pk))
        self.assertEqual((entry.action_flag, entry.user_id), (ADDITION, self.admin.pk))
        self.authorization.refresh_from_db()
        self.assertIsNotNone(self.authorization.completed_at)

    def test_deny_redirects_with_access_denied(self):
        response = self.client.post(self.url, {"decision": "deny"})
        query = parse_qs(urlsplit(continue_url(response)).query)
        self.assertEqual(query["error"], ["access_denied"])
        self.assertEqual(query["state"], ["xyz"])
        self.assertEqual(query["iss"], [issuer()])
        self.assertFalse(McpConnection.objects.exists())

    def test_a_request_is_answered_once(self):
        self.client.post(self.url, APPROVE)
        response = self.client.post(self.url, APPROVE)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(McpConnection.objects.count(), 1)

    def test_lost_race_is_an_error_page(self):
        with patch("apps.mcp_server.models.McpAuthorizationRequest.try_complete", return_value=False):
            response = self.client.post(self.url, APPROVE)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(McpConnection.objects.exists())

    def test_invalid_form_is_shown_again_without_answering(self):
        response = self.client.post(self.url, {**APPROVE, "duration": "forever", "access_level": "root"})
        self.assertEqual(response.status_code, 400)
        self.assertTemplateUsed(response, "mcp_server/oauth/consent.html")
        self.authorization.refresh_from_db()
        self.assertIsNone(self.authorization.completed_at)

    def test_post_needs_csrf_and_an_admin(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.admin)
        self.assertEqual(csrf_client.post(self.url, APPROVE).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.post(self.url, APPROVE).status_code, 302)
        self.assertFalse(McpConnection.objects.exists())

    def test_redirect_url_is_html_escaped(self):
        authorization = make_request(state='"><script>x</script>&a')
        response = self.client.post(reverse("mcp_server:consent", args=[authorization.pk]), {"decision": "deny"})
        body = response.content.decode()
        self.assertNotIn("<script>", body)
        self.assertEqual(parse_qs(urlsplit(continue_url(response)).query)["state"], ['"><script>x</script>&a'])
