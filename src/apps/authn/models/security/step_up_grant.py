"""Short-lived account step-up grants: proof that a member just answered a code sent to a trusted contact."""

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import ProjectControlModel


class AccountStepUpGrant(ProjectControlModel):
    """A member re-confirmed their identity through a verified email or phone and may make ordinary profile edits.

    The client holds the secret (returned once, when the code is accepted). Its stored digest includes the verified
    login session. A grant is bound to one member and one purpose and is revoked with the member's sessions.
    """

    class Purpose(models.TextChoices):
        PROFILE_UPDATE = "profile_update", "Profile update"

    class Channel(models.TextChoices):
        EMAIL = "email", "Email"
        SMS = "sms", "SMS"

    member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="+",
    )
    secret_hash = models.CharField(max_length=128, help_text="SHA-256 (hex) of the secret handed to the client.")
    purpose = models.CharField(max_length=32, choices=Purpose.choices, default=Purpose.PROFILE_UPDATE)
    channel = models.CharField(
        max_length=8, choices=Channel.choices, help_text="Channel of the code that unlocked this grant."
    )
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Account step-up grant"
        indexes = [
            models.Index(fields=["member", "purpose", "expires_at"], name="authn_step_up_member_idx"),
        ]

    def __str__(self):
        return f"Step-up grant {str(self.pk)[:8]} [{self.purpose}]"

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None and self.expires_at > timezone.now()
