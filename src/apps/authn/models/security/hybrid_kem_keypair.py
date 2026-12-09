"""The hybrid post-quantum key pairs that encrypt passwords in transit (sibling of ``RSAKeypair``)."""

import base64
import uuid

from cryptography.hazmat.primitives.asymmetric import mlkem, x25519
from django.db import models, transaction
from django.utils import timezone

from apps.core.models import ProjectControlModel

# HPKE (RFC 9180) base mode: KEM X-Wing (ML-KEM-768 + X25519, draft-connolly-cfrg-xwing-kem-06, HPKE KEM 0x647a),
# KDF HKDF-SHA384, AEAD AES-256-GCM. Clients must refuse a public key advertised under any other name.
HYBRID_ALGORITHM = "hpke-xwing-mlkem768-x25519-hkdf-sha384-aes-256-gcm"

MLKEM768_SEED_BYTES = 64
MLKEM768_PUBLIC_KEY_BYTES = 1184
X25519_KEY_BYTES = 32


class HybridKEMKeypair(ProjectControlModel):
    """
    One rotating hybrid key pair. Public key = base64(ML-KEM-768 encapsulation key || X25519 public key), the X-Wing
    serialisation. Private key = base64(ML-KEM-768 seed (64 bytes) || X25519 private key), encrypted at rest.
    """

    key_id = models.UUIDField(default=uuid.uuid4, editable=False, unique=True, help_text="Key identifier (UUID).")
    name = models.CharField(max_length=255, default="auth-encryption", help_text="Label for this key pair.")
    algorithm = models.CharField(max_length=64, default=HYBRID_ALGORITHM, editable=False)
    public_key = models.TextField(blank=True, help_text="Base64 X-Wing public key (1,216 bytes).")
    private_key = models.TextField(blank=True, help_text="Private key, encrypted at rest.")
    is_active = models.BooleanField(default=True, help_text="Whether this key pair is currently active.")
    rotated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Hybrid PQ Keypair"
        verbose_name_plural = "Hybrid PQ Keypairs"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["name"],
                condition=models.Q(is_active=True),
                name="authn_one_active_hybrid_kem_name",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.key_id})"

    @staticmethod
    def generate_keypair() -> tuple[str, str]:
        """Generate a new key pair and return (public_b64, private_b64). The private half is not yet encrypted."""
        mlkem_key = mlkem.MLKEM768PrivateKey.generate()
        x25519_key = x25519.X25519PrivateKey.generate()
        public = mlkem_key.public_key().public_bytes_raw() + x25519_key.public_key().public_bytes_raw()
        private = mlkem_key.private_bytes_raw() + x25519_key.private_bytes_raw()
        return base64.b64encode(public).decode("ascii"), base64.b64encode(private).decode("ascii")

    @property
    def decrypted_private_key(self) -> str:
        """The private key (base64), decrypted from its at-rest format."""
        from apps.authn.services.security.rsa.key_encryption import decrypt_pem

        return decrypt_pem(self.private_key)

    def save(self, *args, **kwargs):
        """Generate keys if missing and encrypt the private key at rest."""
        from apps.authn.services.security.rsa.key_encryption import encrypt_pem, is_encrypted

        if not self.public_key or not self.private_key:
            self.public_key, self.private_key = self.generate_keypair()
        if self.private_key and not is_encrypted(self.private_key):
            self.private_key = encrypt_pem(self.private_key)
        super().save(*args, **kwargs)

    @transaction.atomic
    def rotate(self) -> "HybridKEMKeypair":
        """Retire this key and return a new active row; the retired row keeps its key for the grace window."""
        current = type(self).objects.select_for_update().get(pk=self.pk)
        if not current.is_active:
            raise ValueError("Only an active hybrid keypair can be rotated.")
        retired_at = timezone.now()
        current.is_active = False
        current.rotated_at = retired_at
        current.save(update_fields=["is_active", "rotated_at", "updated_at"])
        replacement = type(self).objects.create(name=current.name, is_active=True)
        self.is_active = False
        self.rotated_at = retired_at
        return replacement

    def deactivate(self):
        """Mark this key pair inactive without deleting it."""
        self.is_active = False
        self.rotated_at = timezone.now()
        self.save(update_fields=["is_active", "rotated_at", "updated_at"])
