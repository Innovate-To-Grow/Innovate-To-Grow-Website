"""A-S2: an MCP grant ends with the account trust it was approved under.

Deactivating the owner, removing their Admin access or changing their password (a change or a reset) revokes every
connection they approved and every token those hold; so do the Members admin's bulk actions, which save no member, and
any later request through a grant whose owner is no longer an active Admin. Django's password-hash upgrade at sign-in
and unrelated saves leave the grants alone.
"""

import uuid
from datetime import timedelta

from django.contrib.auth.forms import SetPasswordForm
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.authn.models import Member
from apps.mcp_server.models import McpAccessToken, McpConnection, McpRefreshToken
from apps.mcp_server.services.oauth.owners import (
    DEACTIVATED,
    DEMOTED,
    NOT_ADMIN,
    PASSWORD_CHANGED,
    PROMOTED,
    REACTIVATED,
    account_change,
    remember_account,
)
from apps.mcp_server.services.oauth.tokens import issue_tokens
from apps.mcp_server.tests.helpers import CLAUDE_CIMD, McpTestClient, make_admin, make_connection

NEW_PASSWORD = "Fresh-Owner-Pass-917!"
MEMBERS = reverse("admin:authn_member_changelist")


class OwnerRevocationTestCase(TestCase):
    def setUp(self):
        self.owner = make_admin("owner@example.com")
        self.connection = make_connection(self.owner)
        self.pair = issue_tokens(self.connection)
        self.bystander = make_connection(make_admin("bystander@example.com"))
        issue_tokens(self.bystander)

    def assert_revoked(self, reason):
        self.connection.refresh_from_db()
        self.assertEqual((self.connection.is_revoked, self.connection.revoke_reason), (True, reason))
        for model in (McpAccessToken, McpRefreshToken):
            with self.subTest(model=model.__name__):
                live = model.objects.filter(connection=self.connection, revoked_at__isnull=True)
                self.assertFalse(live.exists())
        self.assertFalse(McpConnection.objects.get(pk=self.bystander.pk).is_revoked)
        self.assertTrue(McpAccessToken.objects.filter(connection=self.bystander, revoked_at__isnull=True).exists())

    def assert_kept(self):
        self.connection.refresh_from_db()
        self.assertFalse(self.connection.is_revoked)
        self.assertTrue(McpAccessToken.objects.filter(connection=self.connection, revoked_at__isnull=True).exists())


class AccountChangeRevokesTest(OwnerRevocationTestCase):
    def test_deactivating_the_owner(self):
        self.owner.is_active = False
        self.owner.save()

        self.assert_revoked(DEACTIVATED)

    def test_removing_admin_access(self):
        self.owner.is_staff = False
        self.owner.save(update_fields=["is_staff"])

        self.assert_revoked(DEMOTED)

    def test_a_password_change(self):
        self.owner.set_password(NEW_PASSWORD)
        self.owner.save(update_fields=["password"])

        self.assert_revoked(PASSWORD_CHANGED)

    def test_a_password_reset(self):
        form = SetPasswordForm(self.owner, {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD})
        self.assertTrue(form.is_valid(), form.errors)
        form.save()

        self.assert_revoked(PASSWORD_CHANGED)

    def test_the_bearer_token_stops_working_at_once(self):
        self.owner.is_active = False
        self.owner.save()

        self.assertEqual(McpTestClient(self.pair["access_token"]).post("ping").status_code, 401)

    def test_a_reactivated_owner_gets_no_old_grant_back(self):
        # A bulk action (no post_save) deactivated the owner before: reactivating them still revokes.
        Member.objects.filter(pk=self.owner.pk).update(is_active=False)
        owner = Member.objects.get(pk=self.owner.pk)
        owner.is_active = True
        owner.save()

        self.assert_revoked(REACTIVATED)

    def test_making_the_owner_an_admin_again_revokes_too(self):
        Member.objects.filter(pk=self.owner.pk).update(is_staff=False, is_superuser=False)
        owner = Member.objects.get(pk=self.owner.pk)
        owner.is_staff = True
        owner.save()

        self.assert_revoked(PROMOTED)


class AccountChangeKeepsTest(OwnerRevocationTestCase):
    def test_django_rehashing_the_same_password_at_sign_in(self):
        # What ``AbstractBaseUser.check_password``'s setter does when the hasher's parameters changed.
        self.owner.set_password("pw-Admin-123!")
        self.owner._password = None
        self.owner.save(update_fields=["password"])

        self.assert_kept()

    def test_unrelated_saves(self):
        self.owner.first_name = "Renamed"
        self.owner.save()
        self.owner.save(update_fields=["first_name"])

        self.assert_kept()
        with self.assertNumQueries(0):
            remember_account(Member, self.owner, update_fields=frozenset({"first_name"}))

    def test_a_member_whose_row_is_gone_is_left_alone(self):
        ghost = Member(pk=uuid.uuid4(), email="ghost@example.com")
        ghost._state.adding = False

        remember_account(Member, ghost)

        self.assertNotIn("_mcp_stored_account", ghost.__dict__)

    def test_a_stale_value_this_save_does_not_write(self):
        stored = {"is_active": True, "is_staff": True, "password": "hash"}
        stale = Member(is_active=False, is_staff=False, password="other")
        self.assertIsNone(account_change(stored, stale, ["first_name"]))
        self.assertEqual(account_change(stored, stale, ["is_staff"]), DEMOTED)

    def test_creating_an_admin(self):
        make_admin("new@example.com")

        self.assert_kept()


class GuardsRevokeTest(OwnerRevocationTestCase):
    def test_the_bearer_check_revokes_a_grant_whose_owner_lost_access_without_a_save(self):
        Member.objects.filter(pk=self.owner.pk).update(is_staff=False, is_superuser=False)

        self.assertEqual(McpTestClient(self.pair["access_token"]).post("ping").status_code, 401)

        self.assert_revoked(NOT_ADMIN)

    def test_the_token_endpoint_revokes_it_too(self):
        Member.objects.filter(pk=self.owner.pk).update(is_active=False)
        data = {"grant_type": "refresh_token", "refresh_token": self.pair["refresh_token"], "client_id": CLAUDE_CIMD}

        response = self.client.post("/mcp/oauth/token", data)

        self.assertEqual(response.json()["error"], "invalid_grant")
        self.assert_revoked(NOT_ADMIN)


class BulkMemberActionsTest(OwnerRevocationTestCase):
    def setUp(self):
        super().setUp()
        self.actor = make_admin("actor@example.com")
        self.client.force_login(self.actor)

    def act(self, action):
        return self.client.post(MEMBERS, {"action": action, "_selected_action": [self.owner.pk]}, follow=True)

    def test_the_deactivate_action_revokes(self):
        self.assertEqual(self.act("deactivate_members").status_code, 200)

        self.assertFalse(Member.objects.get(pk=self.owner.pk).is_active)
        self.assert_revoked(DEACTIVATED)

    def test_the_activate_action_revokes_a_stale_inactive_admins_grants(self):
        Member.objects.filter(pk=self.owner.pk).update(is_active=False)

        self.assertEqual(self.act("activate_members").status_code, 200)

        owner = Member.objects.get(pk=self.owner.pk)
        self.assertEqual((owner.is_active, owner.is_staff), (True, False))
        self.assert_revoked(DEMOTED)

    def test_activating_members_who_were_never_admins_touches_no_grant(self):
        plain = Member.objects.create_user(email="plain@example.com", password="pw-Plain-123!", is_active=False)

        self.client.post(MEMBERS, {"action": "activate_members", "_selected_action": [plain.pk]})

        self.assert_kept()


class RevokedGrantsAreFinalTest(OwnerRevocationTestCase):
    def test_an_already_revoked_or_expired_grant_keeps_its_own_reason(self):
        self.connection.revoke(reason="Revoked in I2G Admin")
        expired = make_connection(self.owner, expires_at=timezone.now() - timedelta(hours=1))

        self.owner.is_active = False
        self.owner.save()

        self.connection.refresh_from_db()
        self.assertEqual(self.connection.revoke_reason, "Revoked in I2G Admin")
        expired.refresh_from_db()
        self.assertEqual(expired.revoke_reason, DEACTIVATED)
