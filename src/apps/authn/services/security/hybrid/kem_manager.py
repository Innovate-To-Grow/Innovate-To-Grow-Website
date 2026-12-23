"""Hybrid key-pair management: one active row per name, daily rotation, a decryption grace window and a purge.

The schedule is the RSA keys' (``rsa_manager``): rotate after 1 day, decrypt retired keys for 24 h, delete them 48 h
after retirement.
"""

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.authn.models import HybridKEMKeypair

from ..rsa.rsa_manager import AUTH_KEY_NAME, KEY_PURGE_RETENTION, KEY_ROTATION_INTERVAL


@transaction.atomic
def get_or_create_auth_kem_keypair() -> HybridKEMKeypair:
    """The active hybrid key pair, created on first use and rotated once older than the rotation interval."""
    purge_retired_auth_kem_keypairs()
    keypair = HybridKEMKeypair.objects.select_for_update().filter(name=AUTH_KEY_NAME, is_active=True).first()
    if keypair is None:
        # The partial unique constraint arbitrates a concurrent first create; the savepoint keeps the outer
        # transaction usable when another request wins.
        try:
            with transaction.atomic():
                return HybridKEMKeypair.objects.create(name=AUTH_KEY_NAME, is_active=True)
        except IntegrityError:
            return HybridKEMKeypair.objects.select_for_update().get(name=AUTH_KEY_NAME, is_active=True)
    if timezone.now() - keypair.created_at > KEY_ROTATION_INTERVAL:
        return keypair.rotate()
    return keypair


def purge_retired_auth_kem_keypairs(*, now=None) -> int:
    """Delete retired hybrid keys after the 48-hour retention window."""
    cutoff = (now or timezone.now()) - KEY_PURGE_RETENTION
    stale = HybridKEMKeypair.objects.filter(name=AUTH_KEY_NAME, is_active=False).filter(
        Q(rotated_at__lte=cutoff) | Q(rotated_at__isnull=True, updated_at__lte=cutoff)
    )
    deleted, _ = stale.delete()
    return deleted


def get_kem_public_key() -> tuple[str, str, str]:
    """(algorithm, base64 public key, key id) of the active hybrid key pair."""
    keypair = get_or_create_auth_kem_keypair()
    return keypair.algorithm, keypair.public_key, str(keypair.key_id)
