"""
Password transport: how the browser encrypts a password before sending it, and how the server stores the private keys
that decrypt it. See docs/architecture/post-quantum-migration.md.

The values here are the defaults for every deployment; production reads each from the environment of the same name
(config/settings/production/security.py) so an operator can roll back without a code change.
"""

# Which password-transport scheme the public-key endpoint advertises and the server accepts:
#   "rsa"              – advertise RSA-OAEP only; still accept a hybrid ciphertext made with a key in its grace period
#                        (rollback switch: browsers fall back to RSA on the next key fetch).
#   "hybrid_preferred" – advertise both; browsers that can use the hybrid scheme do, others use RSA-OAEP.
#   "hybrid_only"      – advertise both; refuse RSA-OAEP ciphertexts (only once logs show no RSA traffic).
# Hybrid = HPKE (RFC 9180) with the X-Wing ML-KEM-768 + X25519 KEM, HKDF-SHA384 and AES-256-GCM.
AUTH_PASSWORD_ENCRYPTION = "hybrid_preferred"  # nosec B105 - a scheme name, not a password
AUTH_PASSWORD_ENCRYPTION_CHOICES = ("rsa", "hybrid_preferred", "hybrid_only")

# How a stored private key (RSA or hybrid) is encrypted at rest when it is written:
#   "aes256gcm" – AES-256-GCM, key derived from SECRET_KEY with HKDF-SHA384.
#   "fernet"    – the earlier Fernet format (AES-128-CBC + HMAC-SHA256); only for rolling back to a release that
#                 cannot read "aes256gcm": deploy with this value first, then run
#                 `manage.py reencrypt_auth_private_keys --to fernet`, then roll back.
# Both formats are always readable; `manage.py reencrypt_auth_private_keys` rewrites stored keys in the chosen format.
AUTH_KEY_AT_REST_ALGORITHM = "aes256gcm"
AUTH_KEY_AT_REST_ALGORITHM_CHOICES = ("aes256gcm", "fernet")
