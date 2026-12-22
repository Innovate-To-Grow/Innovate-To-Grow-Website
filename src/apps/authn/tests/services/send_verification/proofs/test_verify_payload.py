"""verify_payload: only an unexpired proof signed with a configured secret, at the policy's algorithm and cost, passes."""

from datetime import timedelta
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.authn.services.send_verification.proofs.verification import verify_payload
from apps.authn.services.send_verification.rules.exceptions import SendVerificationExpired, SendVerificationInvalid

from .proof_factory import COST, PREVIOUS_SECRET, edit_parameters, encode, policy, solved_payload


class VerifyPayloadSignatureTests(SimpleTestCase):
    def test_proof_signed_with_the_current_secret_passes(self):
        self.assertIsNone(verify_payload(solved_payload(), policy()))

    def test_proof_signed_with_the_previous_secret_passes_during_rotation(self):
        payload = solved_payload(secret=PREVIOUS_SECRET)

        self.assertIsNone(verify_payload(payload, policy(hmac_secret_previous=PREVIOUS_SECRET)))

    def test_proof_signed_with_a_retired_secret_is_rejected(self):
        payload = solved_payload(secret=PREVIOUS_SECRET)

        with self.assertLogs("apps.authn.send_verification", level="INFO") as logs:
            with self.assertRaises(SendVerificationInvalid):
                verify_payload(payload, policy())
        self.assertIn("send_verification.proof_invalid", logs.output[0])

    def test_forged_signature_is_rejected_even_with_a_valid_solution(self):
        payload = solved_payload(secret="attacker-chosen-secret")  # nosec B106 - test-only value

        with self.assertRaises(SendVerificationInvalid):
            verify_payload(payload, policy(hmac_secret_previous=PREVIOUS_SECRET))

    def test_tampering_with_the_signed_data_breaks_the_signature(self):
        payload = edit_parameters(solved_payload(), data={"challenge_id": "someone-else", "operation": "register"})

        with self.assertRaises(SendVerificationInvalid):
            verify_payload(payload, policy())

    def test_expired_proof_is_reported_as_expired(self):
        payload = solved_payload(expires_in=timedelta(minutes=-5))

        with self.assertRaises(SendVerificationExpired):
            verify_payload(payload, policy())

    def test_library_parse_failures_are_invalid_proofs(self):
        with patch("altcha.verify_solution", side_effect=ValueError("malformed")) as verify:
            with self.assertRaises(SendVerificationInvalid):
                verify_payload(solved_payload(), policy(hmac_secret_previous=PREVIOUS_SECRET))

        # Every configured secret is tried before giving up.
        self.assertEqual(verify.call_count, 2)

    def test_key_secret_rotation_tries_each_signing_and_key_secret_pair(self):
        config = policy(hmac_key_secret="key-now", hmac_key_secret_previous="key-before")
        with patch("altcha.verify_solution", side_effect=ValueError("malformed")) as verify:
            with self.assertRaises(SendVerificationInvalid):
                verify_payload(solved_payload(), config)

        self.assertEqual(
            [call.kwargs["hmac_key_secret"] for call in verify.call_args_list],
            ["key-now", "key-before"],
        )


class VerifyPayloadShapeTests(SimpleTestCase):
    def assert_invalid(self, payload, config=None, **kwargs):
        with patch("altcha.verify_solution") as verify:
            with self.assertRaises(SendVerificationInvalid) as caught:
                verify_payload(payload, config or policy(), **kwargs)
        verify.assert_not_called()
        return caught.exception

    def test_missing_or_non_string_payload_is_invalid(self):
        for payload in ("", None, 123, {"challenge": {}}):
            with self.subTest(payload=payload):
                self.assert_invalid(payload)

    def test_oversized_payload_is_rejected_before_parsing(self):
        error = self.assert_invalid(solved_payload(), policy(max_payload_bytes=64))

        self.assertEqual(error.detail, "Verification payload is too large.")

    def test_payload_at_the_size_limit_is_parsed(self):
        payload = solved_payload()

        self.assertIsNone(verify_payload(payload, policy(max_payload_bytes=len(payload))))

    def test_non_base64_and_non_object_payloads_are_invalid(self):
        for payload in ("not base64!", encode(["a", "list"]), encode("text"), "bm90IGpzb24="):
            with self.subTest(payload=payload):
                self.assert_invalid(payload)

    def test_payload_without_parameters_is_invalid(self):
        for document in ({}, {"challenge": "flat"}, {"challenge": {"parameters": ["x"]}}):
            with self.subTest(document=document):
                self.assert_invalid(encode(document))

    def test_unknown_or_unexpected_algorithm_is_invalid(self):
        for algorithm in ("SHA-256", None, 7):
            with self.subTest(algorithm=algorithm):
                self.assert_invalid(edit_parameters(solved_payload(), algorithm=algorithm))

    def test_cost_must_be_the_exact_positive_integer_the_policy_demands(self):
        for cost in (COST - 1, COST + 1, str(COST), float(COST), True, 0, -COST, None):
            with self.subTest(cost=cost):
                self.assert_invalid(edit_parameters(solved_payload(), cost=cost))

    def test_boolean_cost_is_rejected_even_when_the_policy_cost_is_one(self):
        self.assert_invalid(edit_parameters(solved_payload(), cost=True), policy(cost=1))

    def test_explicit_cost_and_algorithm_override_the_policy(self):
        payload = solved_payload()

        self.assertIsNone(verify_payload(payload, policy(cost=COST * 50), cost=COST))
        self.assert_invalid(payload, policy(), cost=COST * 50)
        self.assert_invalid(payload, policy(), algorithm="SHA-512")
