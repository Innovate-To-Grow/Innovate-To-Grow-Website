"""Decrypting a password the browser sealed with the hybrid post-quantum public key.

Wire format of one encrypted field: ``hpke1:`` + base64(enc || ciphertext), where ``enc`` is the 1,120-byte X-Wing
encapsulation and ``ciphertext`` the AES-256-GCM output (plaintext + 16-byte tag), produced by a single-shot HPKE
base-mode seal (RFC 9180 §6.1) with suite X-Wing / HKDF-SHA384 / AES-256-GCM. The HPKE ``info`` is
``INFO_LABEL || key_id``, which binds every ciphertext to the key it names. The prefix makes the scheme explicit: a
value without it is handled by the RSA-OAEP path, unchanged.
"""

import base64
import binascii
import uuid

from cryptography.hazmat.primitives import hpke
from cryptography.hazmat.primitives.asymmetric import mlkem, x25519
from django.utils import timezone

from apps.authn.models import HybridKEMKeypair
from apps.authn.models.security.hybrid_kem_keypair import HYBRID_ALGORITHM, MLKEM768_SEED_BYTES, X25519_KEY_BYTES

from ..rsa.decryption import RSADecryptionError
from ..rsa.rsa_manager import AUTH_KEY_NAME, KEY_DECRYPTION_GRACE_PERIOD

HYBRID_PREFIX = "hpke1:"
INFO_LABEL = b"i2g/authn/password-transport/v1\x00"
_SUITE = hpke.Suite(hpke.KEM.MLKEM768_X25519, hpke.KDF.HKDF_SHA384, hpke.AEAD.AES_256_GCM)
_ENC_BYTES = 1120
_TAG_BYTES = 16
# Bounds the work an unauthenticated request can cause: a 1 KiB password seals to ~2.2 KB, ~2.9 KB in base64.
MAX_HYBRID_VALUE_CHARS = 4096


class HybridDecryptionError(RSADecryptionError):
    """A hybrid ciphertext could not be decrypted. Subclasses RSADecryptionError so every existing caller that maps
    a decryption failure to a validation error handles both schemes the same way."""


def is_hybrid_ciphertext(value: str) -> bool:
    """Whether ``value`` is an explicitly labelled hybrid ciphertext."""
    return bool(value) and value.startswith(HYBRID_PREFIX)


def _decryption_keypair(key_id: str) -> HybridKEMKeypair:
    """The named hybrid key: active, or retired within the decryption grace period."""
    try:
        parsed = uuid.UUID(str(key_id))
    except ValueError as exc:
        raise HybridDecryptionError("Malformed hybrid key identifier.") from exc
    keypair = HybridKEMKeypair.objects.filter(key_id=parsed, name=AUTH_KEY_NAME).first()
    if keypair is None:
        raise HybridDecryptionError("Unknown hybrid key identifier.")
    if keypair.algorithm != HYBRID_ALGORITHM:
        raise HybridDecryptionError("Unsupported hybrid key algorithm.")
    if not keypair.is_active:
        retired_at = keypair.rotated_at
        if retired_at is None or retired_at <= timezone.now() - KEY_DECRYPTION_GRACE_PERIOD:
            raise HybridDecryptionError("Hybrid key identifier has expired.")
    return keypair


def _private_key(keypair: HybridKEMKeypair) -> hpke.MLKEM768X25519PrivateKey:
    raw = base64.b64decode(keypair.decrypted_private_key, validate=True)
    if len(raw) != MLKEM768_SEED_BYTES + X25519_KEY_BYTES:
        raise HybridDecryptionError("Stored hybrid private key has the wrong length.")
    return hpke.MLKEM768X25519PrivateKey(
        mlkem.MLKEM768PrivateKey.from_seed_bytes(raw[:MLKEM768_SEED_BYTES]),
        x25519.X25519PrivateKey.from_private_bytes(raw[MLKEM768_SEED_BYTES:]),
    )


def hpke_info(key_id: str) -> bytes:
    """The HPKE ``info`` for a ciphertext addressed to ``key_id`` (the browser builds the same bytes)."""
    return INFO_LABEL + str(key_id).encode("ascii")


def decrypt_hybrid_password(value: str, key_id: str | None) -> str:
    """Decrypt one ``hpke1:`` field; ``key_id`` is required because the ciphertext is bound to it."""
    if not is_hybrid_ciphertext(value):
        raise HybridDecryptionError("Not a hybrid ciphertext.")
    if not key_id:
        raise HybridDecryptionError("A key identifier is required for a hybrid ciphertext.")
    if len(value) > MAX_HYBRID_VALUE_CHARS:
        raise HybridDecryptionError("Hybrid ciphertext is too long.")
    try:
        sealed = base64.b64decode(value[len(HYBRID_PREFIX) :], validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HybridDecryptionError("Hybrid ciphertext is not valid base64.") from exc
    if len(sealed) < _ENC_BYTES + _TAG_BYTES:
        raise HybridDecryptionError("Hybrid ciphertext is too short.")
    keypair = _decryption_keypair(key_id)
    try:
        plaintext = _SUITE.decrypt(sealed, _private_key(keypair), info=hpke_info(keypair.key_id))
        return plaintext.decode("utf-8")
    except HybridDecryptionError:
        raise
    except Exception as exc:  # InvalidTag, a bad stored key, or non-UTF-8 plaintext: one opaque failure
        raise HybridDecryptionError("Failed to decrypt hybrid ciphertext.") from exc
