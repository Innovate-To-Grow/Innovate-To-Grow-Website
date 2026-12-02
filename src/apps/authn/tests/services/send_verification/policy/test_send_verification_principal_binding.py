"""A proof, and the request id it creates, belong to the browser session that obtained them."""

import uuid
from types import SimpleNamespace
from unittest.mock import Mock

from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings

from apps.authn.models import SendVerificationChallenge, SendVerificationRequest
from apps.authn.services.send_verification.proofs.challenges import issue_challenge
from apps.authn.services.send_verification.rules.exceptions import SendVerificationInvalid
from apps.authn.tests.services.send_verification.policy.verified_requests import send, verified_request


def from_other_session(request):
    return SimpleNamespace(data=dict(request.data), user=request.user, session=SimpleNamespace(session_key="thief"))


@override_settings(
    SEND_VERIFICATION_TEST_AUTOSOLVE=False,
    SEND_VERIFICATION_MODE="enforce",
    SEND_VERIFICATION_COST=10,
    SEND_VERIFICATION_DESTINATION_COOLDOWN_SECONDS=0,
)
class SendVerificationPrincipalBindingTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_proof_cannot_be_spent_from_another_session(self):
        request = verified_request()
        provider = Mock(return_value={"message": "sent"})

        response = send(from_other_session(request), provider)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "verification_context_mismatch")
        provider.assert_not_called()
        self.assertEqual(SendVerificationChallenge.objects.get().status, "pending")
        self.assertFalse(SendVerificationRequest.objects.exists())

    def test_finished_request_id_cannot_be_replayed_from_another_session(self):
        request = verified_request()
        provider = Mock(return_value={"message": "sent"})
        self.assertEqual(send(request, provider).status_code, 202)

        response = send(from_other_session(request), provider)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "verification_context_mismatch")
        self.assertNotIn("message", response.data)
        provider.assert_called_once()

    def test_unknown_challenge_id_is_invalid(self):
        request = verified_request()
        request.data["verification_challenge_id"] = str(uuid.uuid4())
        provider = Mock(return_value={"message": "sent"})

        response = send(request, provider)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "verification_invalid")
        provider.assert_not_called()

    def test_unknown_operation_is_never_issued_a_challenge(self):
        http_request = RequestFactory().post("/authn/send-verification/challenge/")

        with self.assertRaisesMessage(SendVerificationInvalid, "Unknown verification operation."):
            issue_challenge(
                http_request,
                operation="admin.anything",
                destination_kind="email",
                destination_normalized="member@example.com",
            )

        self.assertFalse(SendVerificationChallenge.objects.exists())
