"""A signed-in Admin and a member with two refresh tokens (one live, one revoked), for the token admin page tests."""

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.authn.models import Member

MODELS = ("outstandingtoken", "blacklistedtoken")


# Production runs with the typed confirmation on, so the pages must hold under it too.
@override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
class TokenAdminCase(TestCase):
    def setUp(self):
        cache.clear()
        self.admin_user = Member.objects.create_superuser(
            password="StrongPass123!", first_name="Ada", last_name="Admin", is_active=True
        )
        self.client.force_login(self.admin_user)
        self.member = Member.objects.create_user(
            password="StrongPass123!", first_name="Mia", last_name="Member", is_active=True
        )
        self.live = RefreshToken.for_user(self.member)  # issued, still usable
        self.revoked = RefreshToken.for_user(self.member)
        self.revoked.blacklist()
        self.live_row = OutstandingToken.objects.get(jti=self.live["jti"])
        self.revoked_row = OutstandingToken.objects.get(jti=self.revoked["jti"])
        self.blacklist_row = BlacklistedToken.objects.get(token=self.revoked_row)
        # The row each page opens, by model.
        self.rows = {"outstandingtoken": self.live_row, "blacklistedtoken": self.blacklist_row}

    def url(self, model, action, *args):
        return reverse(f"admin:token_blacklist_{model}_{action}", args=args)

    def counts(self):
        return OutstandingToken.objects.count(), BlacklistedToken.objects.count()
