"""Signing out revokes the member's account step-up grants: a grant never outlives the logout it was made before."""

from django.core.cache import cache
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.authn.models import AccountStepUpGrant
from apps.authn.tests.helpers import create_test_member

from . import test_verified_update_api as verified_update

CURRENT, UPDATE = verified_update.CURRENT, verified_update.UPDATE


class LogoutRevokesStepUpGrantTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.member = create_test_member("grace@example.com", first_name="Ada", last_name="Lovelace")
        self.other = create_test_member("other@example.com")
        self.refresh = RefreshToken.for_user(self.member)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.refresh.access_token}")
        self.grant = verified_update.VerifiedUpdateApiTests.step_up(self.client, self.member)

    def _patch(self):
        body = {"grant": self.grant, "changes": {"organization": "After logout"}, "expected": CURRENT}
        return self.client.patch(UPDATE, body, format="json")

    def test_a_grant_is_refused_after_logout_even_with_a_still_valid_access_token(self):
        response = self.client.post("/authn/logout/", {"refresh": str(self.refresh)}, format="json")
        self.assertEqual(response.status_code, 204)

        response = self._patch()
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["code"], "step_up_required")
        self.member.refresh_from_db()
        self.assertNotEqual(self.member.organization, "After logout")

    def test_a_refused_logout_revokes_nothing_and_other_members_keep_their_grants(self):
        response = self.client.post("/authn/logout/", {"refresh": "not-a-token"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.client.post("/authn/logout/", {"refresh": str(RefreshToken.for_user(self.other))}, format="json")
        self.assertTrue(AccountStepUpGrant.objects.filter(member=self.member, revoked_at__isnull=True).exists())
        self.assertEqual(self._patch().status_code, 200)
