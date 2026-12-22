from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.authn.models import Member
from apps.mcp_server.models import McpConnection
from apps.mcp_server.tests.helpers import make_admin, make_connection

CHANGELIST = reverse("admin:mcp_server_mcpconnection_changelist")


class ConnectionAdminTest(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.client.force_login(self.admin)
        self.active = make_connection(self.admin, name="Claude on laptop", last_client_info={"name": "claude-ai"})
        self.expired = make_connection(self.admin, name="Old ChatGPT", expires_at=timezone.now() - timedelta(hours=1))
        self.revoked = make_connection(self.admin, name="Revoked one", access_level="read")
        self.revoked.revoke(by=self.admin, reason="test")

    def test_the_list_shows_status_access_and_client(self):
        response = self.client.get(CHANGELIST)

        self.assertEqual(response.status_code, 200)
        for text in ("Claude on laptop", "Active", "Expired", "Revoked", "claude.ai", "Read only"):
            self.assertContains(response, text)
        self.assertContains(response, reverse("admin:mcp_server_connect"))
        self.assertContains(response, 'id="tabs-items"')

    def test_the_list_shows_each_owners_account_now(self):
        # A-S2: a grant only works while its owner is an active Admin; the list says which owners no longer are.
        former, inactive = make_admin("former@example.com"), make_admin("inactive@example.com")
        make_connection(former, name="Former Admin's client")
        make_connection(inactive, name="Inactive owner's client")
        Member.objects.filter(pk=former.pk).update(is_staff=False, is_superuser=False)
        Member.objects.filter(pk=inactive.pk).update(is_active=False)

        response = self.client.get(CHANGELIST)

        for text in ("Owner now", "Active Admin", "Not an Admin", "Deactivated"):
            self.assertContains(response, text)
        model_admin = response.context["cl"].model_admin
        states = {obj.name: model_admin.owner_state(obj)[0] for obj in response.context["cl"].result_list}
        self.assertEqual(states["Former Admin's client"], "Not an Admin")
        self.assertEqual(states["Inactive owner's client"], "Deactivated")
        self.assertEqual(states["Claude on laptop"], "Active Admin")
        detail = self.client.get(reverse("admin:mcp_server_mcpconnection_change", args=[self.active.pk]))
        self.assertContains(detail, "Active Admin")

    def test_the_list_marks_grants_that_can_send_and_sync(self):
        make_connection(self.admin, name="Sender", access_level="full", allow_delivery=True)

        response = self.client.get(CHANGELIST)

        self.assertContains(response, "+ campaign sends and sheet sync", count=1)

    def test_the_status_filter(self):
        for status, name in (("active", "Claude on laptop"), ("expired", "Old ChatGPT"), ("revoked", "Revoked one")):
            with self.subTest(status=status):
                response = self.client.get(CHANGELIST, {"status": status})
                self.assertEqual([obj.name for obj in response.context["cl"].result_list], [name])

    def test_there_is_no_add_page(self):
        self.assertEqual(self.client.get(reverse("admin:mcp_server_mcpconnection_add")).status_code, 403)

    def test_the_detail_page_links_to_its_calls_and_offers_revoke(self):
        response = self.client.get(reverse("admin:mcp_server_mcpconnection_change", args=[self.active.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f"?connection__id__exact={self.active.pk}")
        self.assertContains(response, "claude-ai")
        self.assertContains(
            response, reverse("admin:mcp_server_mcpconnection_revoke_connection", args=[self.active.pk])
        )

    def test_the_revoke_button_asks_then_revokes(self):
        url = reverse("admin:mcp_server_mcpconnection_revoke_connection", args=[self.active.pk])

        response = self.client.get(url)
        self.assertContains(response, "loses access at once")
        self.active.refresh_from_db()
        self.assertFalse(self.active.is_revoked)

        response = self.client.post(url, follow=True)
        self.assertContains(response, "Revoked")
        self.active.refresh_from_db()
        self.assertEqual((self.active.revoked_by, self.active.revoke_reason), (self.admin, "Revoked in I2G Admin"))

        response = self.client.post(url, follow=True)
        self.assertContains(response, "was already revoked")
        self.assertEqual(self.client.put(url).status_code, 405)

    def test_the_bulk_revoke_action(self):
        response = self.client.post(
            CHANGELIST,
            {"action": "revoke_selected", "_selected_action": [self.active.pk, self.revoked.pk]},
            follow=True,
        )

        self.assertContains(response, "Revoked 1 connection(s).")
        self.assertFalse(McpConnection.objects.filter(revoked_at__isnull=True, pk=self.active.pk).exists())

    def test_the_connect_button_goes_to_the_connect_page(self):
        response = self.client.get(reverse("admin:mcp_server_mcpconnection_connect_client"))
        self.assertRedirects(response, reverse("admin:mcp_server_connect"))

    def test_search_by_name_and_client(self):
        response = self.client.get(CHANGELIST, {"q": "laptop"})
        self.assertEqual([obj.name for obj in response.context["cl"].result_list], ["Claude on laptop"])

    def test_a_non_admin_is_sent_to_sign_in(self):
        staff = make_admin("former@example.com")
        staff.is_staff = False
        staff.save()
        self.client.force_login(staff)

        response = self.client.get(CHANGELIST)

        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])
