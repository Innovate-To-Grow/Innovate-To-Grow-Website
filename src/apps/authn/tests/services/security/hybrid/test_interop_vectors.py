"""Cross-implementation gate: values sealed by the browser's pinned HPKE libraries open with the server's code.

The fixture comes from scripts/pqc/generate_hpke_vectors.py (see its docstring for regeneration). The frontend suite
(pages/src/__tests__/lib/security/hybridCrypto.interop.test.ts) checks the opposite direction and pins the library
versions, so upgrading either side without regenerating fails CI.
"""

import base64
import json
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric import mlkem, x25519
from django.test import TestCase

from apps.authn.models import HybridKEMKeypair
from apps.authn.services.security.hybrid.decryption import (
    HYBRID_PREFIX,
    INFO_LABEL,
    HybridDecryptionError,
    decrypt_hybrid_password,
    hpke_info,
)
from apps.authn.services.security.rsa.rsa_manager import AUTH_KEY_NAME

FIXTURE = Path(__file__).resolve().parent / "hpke_xwing_vectors.json"


class InteropVectorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.vectors = json.loads(FIXTURE.read_text())
        # Stored like a real key: the private half goes through the model's at-rest encryption.
        cls.keypair = HybridKEMKeypair.objects.create(
            name=AUTH_KEY_NAME,
            key_id=cls.vectors["key_id"],
            public_key=cls.vectors["public_key"],
            private_key=cls.vectors["server_private_key"],
        )

    def test_fixture_uses_this_releases_info_label(self):
        self.assertEqual(base64.b64decode(self.vectors["info"]), INFO_LABEL + self.vectors["key_id"].encode())
        self.assertEqual(hpke_info(self.vectors["key_id"]), base64.b64decode(self.vectors["info"]))

    def test_server_private_key_matches_the_advertised_public_key(self):
        raw = base64.b64decode(self.vectors["server_private_key"])
        mlkem_pub = mlkem.MLKEM768PrivateKey.from_seed_bytes(raw[:64]).public_key().public_bytes_raw()
        x_pub = x25519.X25519PrivateKey.from_private_bytes(raw[64:]).public_key().public_bytes_raw()
        self.assertEqual(base64.b64encode(mlkem_pub + x_pub).decode(), self.vectors["public_key"])

    def test_every_case_opens_with_the_production_decryption_path(self):
        cases = self.vectors["cases"]
        self.assertGreaterEqual(sum(case["sealed_by"] == "js" for case in cases), 4)
        for case in cases:
            with self.subTest(sealed_by=case["sealed_by"], plaintext=case["plaintext"][:12]):
                value = HYBRID_PREFIX + case["sealed"]
                self.assertEqual(decrypt_hybrid_password(value, self.vectors["key_id"]), case["plaintext"])

    def test_a_vector_under_another_key_id_is_refused(self):
        other = HybridKEMKeypair.objects.create(name=AUTH_KEY_NAME, is_active=False)
        other.rotated_at = other.created_at
        other.save(update_fields=["rotated_at"])
        js_case = next(case for case in self.vectors["cases"] if case["sealed_by"] == "js")
        with self.assertRaises(HybridDecryptionError):
            decrypt_hybrid_password(HYBRID_PREFIX + js_case["sealed"], str(other.key_id))
