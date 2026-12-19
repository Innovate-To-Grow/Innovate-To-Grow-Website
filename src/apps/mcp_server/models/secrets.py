"""Opaque secrets (authorization codes, access and refresh tokens, confirmation codes): generated here, stored hashed.

Only the SHA-256 hex digest of a secret is ever written to the database; the raw value is handed to the client once.
"""

import hashlib
import secrets


def generate_secret(prefix: str) -> str:
    """A fresh 384-bit secret, prefixed so a leaked value is recognisable (``i2gmcp_at_...``)."""
    return f"{prefix}{secrets.token_urlsafe(48)}"


def hash_secret(raw: str) -> str:
    return hashlib.sha256((raw or "").encode("utf-8")).hexdigest()
