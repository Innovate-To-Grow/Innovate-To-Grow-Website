"""
Symmetric encryption of the password-transport private keys at rest (RSA and hybrid).

Two formats, told apart by their prefix; both are always readable:

- ``aes256gcm:`` – AES-256-GCM. Key = HKDF-SHA384(SECRET_KEY, info=_AESGCM_INFO), 32 bytes; a random 96-bit nonce per
  value; the prefix is bound as associated data. Stored as ``aes256gcm:`` + base64url(nonce || ciphertext || tag).
- ``fernet:`` – the earlier format: Fernet (AES-128-CBC + HMAC-SHA256), key = SHA-256(SECRET_KEY).

New writes use ``settings.AUTH_KEY_AT_REST_ALGORITHM``. A value with no known prefix is legacy plaintext and is
returned as-is (it is encrypted on the next save).
"""

import base64
import hashlib
import os

from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.conf import settings

_FERNET_PREFIX = "fernet:"
_AESGCM_PREFIX = "aes256gcm:"
_AESGCM_INFO = b"i2g/authn/private-key-at-rest/aes-256-gcm/v1"
_AESGCM_NONCE_BYTES = 12

ALGORITHM_AESGCM = "aes256gcm"
ALGORITHM_FERNET = "fernet"
_PREFIXES = {ALGORITHM_AESGCM: _AESGCM_PREFIX, ALGORITHM_FERNET: _FERNET_PREFIX}

_DECRYPT_FAILED = "Failed to decrypt private key. Has SECRET_KEY changed?"


def _get_fernet() -> Fernet:
    key = hashlib.sha256(settings.SECRET_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def _get_aesgcm() -> AESGCM:
    key = HKDF(algorithm=hashes.SHA384(), length=32, salt=None, info=_AESGCM_INFO).derive(settings.SECRET_KEY.encode())
    return AESGCM(key)


def _write_algorithm(algorithm: str | None) -> str:
    chosen = algorithm or getattr(settings, "AUTH_KEY_AT_REST_ALGORITHM", ALGORITHM_AESGCM)
    if chosen not in _PREFIXES:
        raise ValueError(f"Unknown at-rest key encryption algorithm: {chosen!r}")
    return chosen


def encrypt_pem(pem_text: str, algorithm: str | None = None) -> str:
    """Encrypt a private-key text and return it with its format prefix (``algorithm`` defaults to the setting)."""
    chosen = _write_algorithm(algorithm)
    if chosen == ALGORITHM_FERNET:
        return _FERNET_PREFIX + _get_fernet().encrypt(pem_text.encode()).decode()
    nonce = os.urandom(_AESGCM_NONCE_BYTES)
    sealed = _get_aesgcm().encrypt(nonce, pem_text.encode(), _AESGCM_PREFIX.encode())
    return _AESGCM_PREFIX + base64.urlsafe_b64encode(nonce + sealed).decode()


def decrypt_pem(stored_text: str) -> str:
    """Decrypt a stored private-key text in either format; legacy plaintext is returned as-is."""
    if stored_text.startswith(_AESGCM_PREFIX):
        try:
            raw = base64.urlsafe_b64decode(stored_text[len(_AESGCM_PREFIX) :].encode())
            nonce, sealed = raw[:_AESGCM_NONCE_BYTES], raw[_AESGCM_NONCE_BYTES:]
            return _get_aesgcm().decrypt(nonce, sealed, _AESGCM_PREFIX.encode()).decode()
        except (InvalidTag, ValueError) as exc:
            raise ValueError(_DECRYPT_FAILED) from exc
    if stored_text.startswith(_FERNET_PREFIX):
        try:
            return _get_fernet().decrypt(stored_text[len(_FERNET_PREFIX) :].encode()).decode()
        except InvalidToken as exc:
            raise ValueError(_DECRYPT_FAILED) from exc
    # Legacy plaintext — return as-is (will be encrypted on next save)
    return stored_text


def is_encrypted(stored_text: str) -> bool:
    """Check whether a stored value is encrypted in any known format."""
    return any(stored_text.startswith(prefix) for prefix in _PREFIXES.values())


def stored_algorithm(stored_text: str) -> str | None:
    """The at-rest format of a stored value (``"aes256gcm"`` / ``"fernet"``), or None for plaintext."""
    for algorithm, prefix in _PREFIXES.items():
        if stored_text.startswith(prefix):
            return algorithm
    return None
