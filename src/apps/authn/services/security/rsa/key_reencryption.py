"""Re-encrypting stored password-transport private keys into one at-rest format (``key_encryption``).

Used after switching ``AUTH_KEY_AT_REST_ALGORITHM`` (upgrade: Fernet -> AES-256-GCM) and before rolling back to a
release that reads only Fernet. Each row is rewritten under a row lock; the key material itself never changes, so
key ids, public keys and in-flight ciphertexts are unaffected. Nothing here logs or returns key material.
"""

from dataclasses import dataclass, field

from django.db import transaction

from .key_encryption import decrypt_pem, encrypt_pem, stored_algorithm


@dataclass
class ReencryptionResult:
    """Row counts per model label: rewritten, already in the target format, and plaintext rows encrypted."""

    rewritten: dict[str, int] = field(default_factory=dict)
    unchanged: dict[str, int] = field(default_factory=dict)

    @property
    def total_rewritten(self) -> int:
        return sum(self.rewritten.values())


def _key_stores():
    """(model, private-key field) pairs whose rows hold an at-rest-encrypted private key."""
    from apps.authn.models import HybridKEMKeypair, RSAKeypair

    return [(RSAKeypair, "private_key_pem"), (HybridKEMKeypair, "private_key")]


def reencrypt_private_keys(target: str, *, dry_run: bool = False) -> ReencryptionResult:
    """Rewrite every stored private key not already in ``target`` format; ``dry_run`` only counts."""
    encrypt_pem("probe", algorithm=target)  # validates ``target`` before touching any row
    result = ReencryptionResult()
    for model, field_name in _key_stores():
        label = model._meta.label
        result.rewritten[label] = 0
        result.unchanged[label] = 0
        for pk in model.objects.values_list("pk", flat=True):
            with transaction.atomic():
                row = model.objects.select_for_update().filter(pk=pk).first()
                stored = getattr(row, field_name, "") if row else ""
                if not stored or stored_algorithm(stored) == target:
                    result.unchanged[label] += 1
                    continue
                if not dry_run:
                    rewritten = encrypt_pem(decrypt_pem(stored), algorithm=target)
                    model.objects.filter(pk=pk).update(**{field_name: rewritten})
                result.rewritten[label] += 1
    return result
