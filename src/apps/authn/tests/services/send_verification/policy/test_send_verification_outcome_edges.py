"""Edge outcomes at the delivery boundary: lost claims, odd provider results and unclassifiable failures."""

from unittest.mock import Mock, patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.exceptions import ValidationError

from apps.authn.models import SendVerificationRequest
from apps.authn.services.send_verification.guard.http import guarded_send
from apps.authn.services.send_verification.rules.hashing import hash_value
from apps.authn.tests.services.send_verification.policy.verified_requests import send, verified_request

OTP_ID = "6f1d3d4e-3c39-4c55-9c38-0e7a4f1b2a11"
HTTP = "apps.authn.services.send_verification.guard.http"


def send_result(request, perform):
    return guarded_send(
        request,
        operation="login.request_code",
        destination_kind="email",
        destination_normalized="member@example.com",
        fingerprint=hash_value("member@example.com"),
        channel="email",
        perform=perform,
    )


@override_settings(
    SEND_VERIFICATION_TEST_AUTOSOLVE=False,
    SEND_VERIFICATION_MODE="enforce",
    SEND_VERIFICATION_COST=10,
    SEND_VERIFICATION_DESTINATION_COOLDOWN_SECONDS=0,
)
class SendVerificationOutcomeEdgeTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_finalize_failure_keeps_the_issued_otp_on_the_unknown_answer(self):
        request = verified_request()
        perform = Mock(return_value=({"challenge_id": OTP_ID}, 202))

        with patch(f"{HTTP}.finalize_send_request", side_effect=RuntimeError("db down")):
            response = send_result(request, perform)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "send_unknown")
        self.assertEqual(response.data["challenge_id"], OTP_ID)
        perform.assert_called_once()

    def test_lost_dispatch_claim_replays_without_calling_the_provider(self):
        request = verified_request()
        provider = Mock(return_value={"message": "sent"})

        with patch(f"{HTTP}.claim_for_dispatch", return_value=False):
            response = send(request, provider)

        provider.assert_not_called()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "send_unknown")
        self.assertEqual(SendVerificationRequest.objects.get().status, "pending")

    def test_non_object_client_error_is_wrapped_and_definitely_failed(self):
        request = verified_request()

        response = send_result(request, lambda: ("Rejected input.", 400))

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data, {"detail": "Rejected input."})
        self.assertEqual(SendVerificationRequest.objects.get().status, "definitely_failed")

    def test_server_error_result_is_recorded_as_unknown(self):
        request = verified_request()

        response = send_result(request, lambda: ({"detail": "upstream"}, 502))

        self.assertEqual(response.status_code, 409)
        self.assertEqual(SendVerificationRequest.objects.get().status, "unknown")

    def test_api_exception_from_the_send_is_a_definite_client_failure(self):
        request = verified_request()

        def perform():
            raise ValidationError({"email": ["Enter a valid email address."]})

        response = send_result(request, perform)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["email"], ["Enter a valid email address."])
        self.assertEqual(SendVerificationRequest.objects.get().status, "definitely_failed")

    def test_unclassifiable_failure_after_the_claim_is_unknown_and_never_retried(self):
        request = verified_request()
        perform = Mock(side_effect=KeyError("surprise"))

        with patch("apps.authn.views.shared.responses.challenge_error_response", side_effect=TypeError("mapping")):
            first = send_result(request, perform)
        replay = send_result(request, perform)

        self.assertEqual(first.status_code, 409)
        self.assertEqual(first.data["code"], "send_unknown")
        self.assertEqual(replay.data["code"], "send_unknown")
        self.assertEqual(SendVerificationRequest.objects.get().status, "unknown")
        perform.assert_called_once()
