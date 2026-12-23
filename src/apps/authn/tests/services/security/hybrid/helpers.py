"""Test helper: seal a password exactly as the browser does (HPKE X-Wing / HKDF-SHA384 / AES-256-GCM, ``hpke1:``)."""

import base64

from cryptography.hazmat.primitives import hpke
from cryptography.hazmat.primitives.asymmetric import mlkem, x25519

from apps.authn.models import HybridKEMKeypair
from apps.authn.services.security.hybrid.decryption import HYBRID_PREFIX, hpke_info

SUITE = hpke.Suite(hpke.KEM.MLKEM768_X25519, hpke.KDF.HKDF_SHA384, hpke.AEAD.AES_256_GCM)


def public_key_of(keypair: HybridKEMKeypair) -> hpke.MLKEM768X25519PublicKey:
    raw = base64.b64decode(keypair.public_key)
    return hpke.MLKEM768X25519PublicKey(
        mlkem.MLKEM768PublicKey.from_public_bytes(raw[:1184]),
        x25519.X25519PublicKey.from_public_bytes(raw[1184:]),
    )


def seal_raw(keypair: HybridKEMKeypair, password: str, *, key_id: str | None = None) -> bytes:
    """enc || ciphertext for ``password``, bound to ``key_id`` (default: the key pair's own id)."""
    return SUITE.encrypt(password.encode(), public_key_of(keypair), info=hpke_info(key_id or str(keypair.key_id)))


def seal(keypair: HybridKEMKeypair, password: str, *, key_id: str | None = None) -> str:
    """The wire value the browser sends: ``hpke1:`` + base64(enc || ciphertext)."""
    return HYBRID_PREFIX + base64.b64encode(seal_raw(keypair, password, key_id=key_id)).decode()
