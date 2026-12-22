"""check_signed_challenge binds a proof to one challenge and operation; extract_verification_fields parses input."""

import uuid
from types import SimpleNamespace

from django.http import QueryDict
from django.test import SimpleTestCase

from apps.authn.services.send_verification.proofs.fields import extract_verification_fields
from apps.authn.services.send_verification.proofs.verification import check_signed_challenge, payload_parameters
from apps.authn.services.send_verification.rules.exceptions import (
    SendVerificationContextMismatch,
    SendVerificationInvalid,
)

from .proof_factory import encode


def payload_with_data(data, *, flat=False) -> str:
    parameters = {"algorithm": "PBKDF2/SHA-256", "cost": 10, "data": data}
    return encode({"parameters": parameters} if flat else {"challenge": {"parameters": parameters}})


class CheckSignedChallengeTests(SimpleTestCase):
    def setUp(self):
        self.challenge = SimpleNamespace(id=uuid.uuid4())

    def test_matching_challenge_and_operation_pass(self):
        payload = payload_with_data({"challenge_id": str(self.challenge.id), "operation": "register"})

        self.assertIsNone(check_signed_challenge(payload, self.challenge, operation="register"))

    def test_flat_payload_parameters_are_read_too(self):
        payload = payload_with_data({"challenge_id": str(self.challenge.id), "operation": "register"}, flat=True)

        self.assertIsNone(check_signed_challenge(payload, self.challenge, operation="register"))

    def test_proof_for_another_challenge_is_a_context_mismatch(self):
        for challenge_id in (str(uuid.uuid4()), "", None):
            with self.subTest(challenge_id=challenge_id):
                payload = payload_with_data({"challenge_id": challenge_id, "operation": "register"})
                with self.assertRaises(SendVerificationContextMismatch):
                    check_signed_challenge(payload, self.challenge, operation="register")

    def test_proof_for_another_operation_is_a_context_mismatch(self):
        for operation in ("login.request_code", "", None):
            with self.subTest(operation=operation):
                payload = payload_with_data({"challenge_id": str(self.challenge.id), "operation": operation})
                with self.assertRaises(SendVerificationContextMismatch):
                    check_signed_challenge(payload, self.challenge, operation="register")

    def test_missing_signed_data_is_a_context_mismatch(self):
        with self.assertRaises(SendVerificationContextMismatch):
            check_signed_challenge(payload_with_data(None), self.challenge, operation="register")

    def test_non_object_signed_data_is_invalid(self):
        for data in (["x"], "challenge", 5):
            with self.subTest(data=data):
                with self.assertRaises(SendVerificationInvalid):
                    check_signed_challenge(payload_with_data(data), self.challenge, operation="register")

    def test_parameters_default_to_empty_when_not_an_object(self):
        self.assertEqual(payload_parameters(encode({"challenge": {"parameters": "x"}})), {})


class ExtractVerificationFieldsTests(SimpleTestCase):
    def test_dict_input_is_parsed_and_payload_is_stripped(self):
        challenge_id, request_id = uuid.uuid4(), uuid.uuid4()
        data = {
            "verification_challenge_id": str(challenge_id),
            "verification_payload": "  abc  ",
            "send_request_id": str(request_id),
        }

        self.assertEqual(extract_verification_fields(data), (challenge_id, "abc", request_id))

    def test_query_dict_input_is_read_through_get(self):
        challenge_id = uuid.uuid4()
        query = QueryDict(mutable=True)
        query.update({"verification_challenge_id": str(challenge_id), "verification_payload": "p"})

        self.assertEqual(extract_verification_fields(query), (challenge_id, "p", None))

    def test_mapping_whose_get_raises_yields_empty_fields(self):
        class Broken:
            def get(self, key):
                raise RuntimeError(key)

        self.assertEqual(extract_verification_fields(Broken()), (None, "", None))

    def test_non_mapping_input_yields_empty_fields(self):
        for data in (None, ["verification_payload"], "text"):
            with self.subTest(data=data):
                self.assertEqual(extract_verification_fields(data), (None, "", None))

    def test_malformed_ids_are_dropped_and_non_string_payload_is_stringified(self):
        data = {"verification_challenge_id": "not-a-uuid", "verification_payload": 42, "send_request_id": ["x"]}

        self.assertEqual(extract_verification_fields(data), (None, "42", None))
