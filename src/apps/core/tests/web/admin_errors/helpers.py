from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.authn.models import Member

URLCONF = "apps.core.tests.web.admin_errors.urls"


@override_settings(ROOT_URLCONF=URLCONF, DEBUG=False)
class AdminErrorTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient(raise_request_exception=False)

    def sign_in(self, *, is_staff=True, is_superuser=False):
        member = Member.objects.create_user(
            email=f"member-{Member.objects.count()}@example.com",
            password="unused-Passw0rd!",  # nosec B106 - test account
            is_active=True,
            is_staff=is_staff,
            is_superuser=is_superuser,
        )
        self.client.force_login(member)
        return member
