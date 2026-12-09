"""
Password transport: how the server stores the private keys that decrypt passwords sent encrypted by the browser.
See docs/architecture/post-quantum-migration.md.

The values here are the defaults for every deployment; production reads each from the environment of the same name
(config/settings/production/security.py) so an operator can roll back without a code change.
"""

# How a stored private key (RSA or hybrid) is encrypted at rest when it is written:
#   "aes256gcm" – AES-256-GCM, key derived from SECRET_KEY with HKDF-SHA384.
#   "fernet"    – the earlier Fernet format (AES-128-CBC + HMAC-SHA256); only for rolling back to a release that
#                 cannot read "aes256gcm": deploy with this value first, then run
#                 `manage.py reencrypt_auth_private_keys --to fernet`, then roll back.
# Both formats are always readable; `manage.py reencrypt_auth_private_keys` rewrites stored keys in the chosen format.
AUTH_KEY_AT_REST_ALGORITHM = "aes256gcm"
AUTH_KEY_AT_REST_ALGORITHM_CHOICES = ("aes256gcm", "fernet")
