"""An over-long address is refused with 400 before the observe path stores it (audit s02a-05; PostgreSQL 500)."""

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.authn.models import SendDestinationState


@override_settings(SEND_VERIFICATION_MODE="observe", SEND_VERIFICATION_TEST_AUTOSOLVE=False)
class ObserveOverlongDestinationTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_overlong_email_without_proof_is_400_and_never_stored(self):
        email = "a" * 250 + "@example.com"
        response = APIClient().post("/authn/login/request-code/", {"email": email}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(SendDestinationState.objects.exists())
