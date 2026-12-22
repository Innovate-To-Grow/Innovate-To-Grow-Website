from django.conf import settings
from django.db import models
from django.db.models.deletion import ProtectedError
from django.db.models.signals import pre_delete
from django.dispatch import receiver

from apps.core.models import ProjectControlModel

from .campaign import EmailCampaign

DELIVERY_STATUS_CHOICES = [
    ("pending", "Pending"),
    ("processing", "Processing"),
    ("retry", "Retry scheduled"),
    # Held back by a delivery limit (a provider pause or a daily budget); "Resume paused recipients" sends them.
    ("paused", "Paused by delivery limits"),
    ("sent", "Sent"),
    ("delivered", "Delivered"),
    ("bounced", "Bounced"),
    ("complained", "Complained"),
    ("rejected", "Rejected"),
    ("failed", "Failed"),
    ("uncertain", "Uncertain delivery"),
]

BOUNCE_TYPE_CHOICES = [
    ("", ""),
    ("Permanent", "Permanent"),
    ("Transient", "Transient"),
    ("Undetermined", "Undetermined"),
]


class RecipientLog(ProjectControlModel):
    campaign = models.ForeignKey(
        "mail.EmailCampaign",
        on_delete=models.CASCADE,
        related_name="recipient_logs",
    )
    member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    email_address = models.EmailField()
    recipient_name = models.CharField(max_length=300, blank=True, default="")
    # The audience's names when the log was created (an event's attendee name); blank on logs created before.
    first_name = models.CharField(max_length=150, blank=True, default="", db_default="")
    last_name = models.CharField(max_length=150, blank=True, default="", db_default="")
    status = models.CharField(max_length=16, choices=DELIVERY_STATUS_CHOICES, default="pending")
    provider = models.CharField(max_length=16, blank=True, default="")
    error_message = models.TextField(blank=True, default="")
    sent_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0, db_default=0)
    available_at = models.DateTimeField(null=True, blank=True)
    claim_token = models.UUIDField(null=True, blank=True, editable=False)
    claimed_at = models.DateTimeField(null=True, blank=True, editable=False)
    uncertain_at = models.DateTimeField(null=True, blank=True, editable=False)

    # SES async event tracking
    provider_message_id = models.CharField(max_length=256, blank=True, default="", db_index=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    bounced_at = models.DateTimeField(null=True, blank=True)
    complained_at = models.DateTimeField(null=True, blank=True)
    bounce_type = models.CharField(max_length=16, blank=True, default="", choices=BOUNCE_TYPE_CHOICES)
    bounce_subtype = models.CharField(max_length=32, blank=True, default="")
    diagnostic_code = models.TextField(blank=True, default="")
    complaint_feedback_type = models.CharField(max_length=32, blank=True, default="")
    last_event_type = models.CharField(max_length=32, blank=True, default="")
    last_event_at = models.DateTimeField(null=True, blank=True)
    last_sns_message_id = models.CharField(max_length=128, blank=True, default="")

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "Recipient Log"
        verbose_name_plural = "Recipient Logs"
        constraints = [
            models.UniqueConstraint(fields=["campaign", "email_address"], name="unique_campaign_recipient"),
        ]

    def __str__(self):
        return f"{self.email_address} — {self.get_status_display()}"


@receiver(pre_delete, sender=RecipientLog)
def protect_retry_delivery_log(sender, instance, using, origin, **kwargs):
    """Retain the submission record even when a log is deleted separately from its campaign."""
    if isinstance(origin, EmailCampaign) or getattr(origin, "model", None) is EmailCampaign:
        # The campaign guard already covers its cascaded logs; an ordinary blast can have thousands.
        return
    if sender.objects.using(using).filter(pk=instance.pk, campaign__retry_source_campaign__isnull=False).exists():
        raise ProtectedError("The recipient log of a submitted retry must be retained.", [instance])
