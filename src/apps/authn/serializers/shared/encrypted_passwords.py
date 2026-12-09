"""Shared helpers for authn serializers."""

from __future__ import annotations

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from apps.authn.constants import ENCRYPTED_FIELD_DECRYPT_FAILED
from apps.authn.services import RSADecryptionError, decrypt_password, is_encrypted_password
from apps.authn.services.security.hybrid.decryption import decrypt_hybrid_password, is_hybrid_ciphertext
from apps.authn.services.security.hybrid.transport_log import (
    SCHEME_HYBRID,
    SCHEME_PLAINTEXT,
    SCHEME_RSA,
    record_scheme,
)

RSA_REFUSED = "This sign-in method is no longer supported. Reload the page and try again."


def _scheme(value: str) -> str:
    """The transport scheme of a submitted value: an explicit ``hpke1:`` label, else RSA by shape, else plaintext.
    RSA ciphertexts from existing browsers carry no label, so the RSA test stays the length heuristic."""
    if is_hybrid_ciphertext(value):
        return SCHEME_HYBRID
    if is_encrypted_password(value):
        return SCHEME_RSA
    return SCHEME_PLAINTEXT


def decrypt_field(value: str, key_id: str | None = None, *, request=None, record: bool = True) -> str:
    """Decrypt a password field sent with either transport scheme.

    A hybrid (``hpke1:``) value is decrypted with the hybrid key named by ``key_id``; an RSA-OAEP value with the
    RSA key (refused when ``AUTH_PASSWORD_ENCRYPTION`` is ``hybrid_only``); a plaintext value is returned only where
    plaintext passwords are allowed (dev/test). Raises ``ValidationError`` on any failure. ``record`` logs the
    scheme once for the request (see ``transport_log``).
    """
    scheme = _scheme(value)
    if record:
        record_scheme(scheme, request)
    if scheme == SCHEME_HYBRID:
        try:
            return decrypt_hybrid_password(value, key_id or None)
        except RSADecryptionError as exc:
            raise serializers.ValidationError(ENCRYPTED_FIELD_DECRYPT_FAILED) from exc
    if scheme == SCHEME_RSA:
        if getattr(settings, "AUTH_PASSWORD_ENCRYPTION", "hybrid_preferred") == "hybrid_only":
            raise serializers.ValidationError(RSA_REFUSED)
        try:
            return decrypt_password(value, key_id or None)
        except RSADecryptionError as exc:
            raise serializers.ValidationError(ENCRYPTED_FIELD_DECRYPT_FAILED) from exc
    if getattr(settings, "REQUIRE_ENCRYPTED_PASSWORDS", False):
        raise serializers.ValidationError("Encrypted password required.")
    return value


def decrypt_password_pair(
    attrs: dict,
    *,
    password_key: str = "new_password",
    confirm_key: str = "new_password_confirm",
    user=None,
    request=None,
    record: bool = True,
) -> str:
    """Decrypt, validate, and confirm a pair of password fields.

    Returns the plaintext new password. Mutates nothing in *attrs*. The scheme is recorded once, for the first field.
    """
    key_id = attrs.get("key_id", "")
    try:
        new_password = decrypt_field(attrs[password_key], key_id, request=request, record=record)
    except serializers.ValidationError as exc:
        raise serializers.ValidationError({password_key: exc.detail}) from exc

    try:
        confirm_password = decrypt_field(attrs[confirm_key], key_id, record=False)
    except serializers.ValidationError as exc:
        raise serializers.ValidationError({confirm_key: exc.detail}) from exc

    if len(new_password) < 8:
        raise serializers.ValidationError({password_key: "Password must be at least 8 characters."})

    try:
        validate_password(new_password, user=user)
    except Exception as exc:  # noqa: BLE001
        raise serializers.ValidationError({password_key: list(exc.messages)}) from exc

    if new_password != confirm_password:
        raise serializers.ValidationError({confirm_key: "Passwords do not match."})

    return new_password
