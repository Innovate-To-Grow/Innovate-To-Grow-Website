"""A number AWS rejects answers 400 and the send is definitely failed, not an unresolved 409 (audit s02a-02)."""

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

import apps.authn.tests  # noqa: F401  installs the auto ALTCHA proof attachment used by the test suite
from apps.authn.models import ContactPhone, Member, SendVerificationRequest
from apps.authn.services import PhoneVerificationInvalid
from apps.authn.tests.helpers.sms_provider import patch_sms_provider


class RejectedNumberTests(TestCase):
    def setUp(self):
        cache.clear()
        patch_sms_provider(self).side_effect = PhoneVerificationInvalid("Invalid phone number.")

    def test_phone_auth_request_is_400_and_definitely_failed(self):
        client = APIClient()
        response = client.post(
            "/authn/phone-auth/request-code/", {"phone_number": "0125550100", "region": "1-US"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        record = SendVerificationRequest.objects.get()
        self.assertEqual(record.status, SendVerificationRequest.Status.DEFINITELY_FAILED)
        lookup = client.get(f"/authn/send-verification/requests/{record.request_id}/")
        self.assertEqual(lookup.data["status"], "definitely_failed")

    def test_contact_phone_verification_request_is_400(self):
        member = Member.objects.create_user(password="x-Password-123", is_active=True)
        phone = ContactPhone.objects.create(member=member, phone_number="0125550101", region="1-US")
        client = APIClient()
        client.force_authenticate(member)
        response = client.post(f"/authn/contact-phones/{phone.pk}/request-verification/", {}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(SendVerificationRequest.objects.get().status, SendVerificationRequest.Status.DEFINITELY_FAILED)
