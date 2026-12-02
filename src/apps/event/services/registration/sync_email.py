import logging

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.authn.models import ContactEmail, Member

logger = logging.getLogger(__name__)


def sync_secondary_email_to_account(member, email_address: str, *, verified: bool = False) -> None:
    """Sync event registration secondary email to the member's account.

    Conflict rules:
    - Already on this member → preserve or upgrade verification.
    - Owned by a different member → skip (don't steal).
    - Brand new → create with the server-verified registration status; subscribed to newsletters only when
      another address of the member is. It becomes the member's one secondary: an earlier secondary becomes
      "other", as the member import does.
    - Race condition (concurrent create) → swallow IntegrityError.
    """
    if not email_address or not email_address.strip():
        return

    normalized = email_address.strip().lower()

    existing = ContactEmail.objects.filter(email_address__iexact=normalized).first()
    if existing:
        if existing.member_id == member.pk:
            if verified and not existing.verified:
                ContactEmail.objects.filter(pk=existing.pk, member=member, email_address__iexact=normalized).update(
                    verified=True, updated_at=timezone.now()
                )
            logger.debug("Secondary email %s already belongs to member %s, skipping.", normalized, member.pk)
        else:
            logger.info(
                "Secondary email %s belongs to another member, not syncing to member %s.",
                normalized,
                member.pk,
            )
        return

    try:
        with transaction.atomic():
            # Serialize with other contact changes of this member (as authn does), then keep one secondary.
            Member.objects.select_for_update().get(pk=member.pk)
            for previous in ContactEmail.objects.select_for_update().filter(member=member, email_type="secondary"):
                previous.email_type = "other"
                previous.save(update_fields=["email_type", "updated_at"])
            ContactEmail.objects.create(
                member=member,
                email_address=normalized,
                email_type="secondary",
                verified=verified,
                # The per-address flag decides the newsletter audience: a member who unsubscribed stays so.
                subscribe=ContactEmail.objects.filter(member=member, subscribe=True).exists(),
            )
        logger.info("Synced secondary email %s to member %s account.", normalized, member.pk)
    except IntegrityError:
        logger.warning(
            "Secondary email %s was claimed concurrently, skipping sync for member %s.", normalized, member.pk
        )
