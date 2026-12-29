"""State read by the action outside its selected rows. Only counts go to the approver or caller."""

from django.utils import timezone


def _affected(name, queryset):
    if name == "revoke_login_links_action":
        from apps.mail.models import LoginLinkToken, SmsLinkToken

        now = timezone.now()
        if queryset.model._meta.label == "event.EventRegistration":
            yield (
                "sms_links",
                SmsLinkToken.objects.filter(registration__in=queryset, expires_at__gt=now).values_list(
                    "pk", "registration_id", "expires_at", "member_id"
                ),
            )
            links = LoginLinkToken.objects.filter(registration__in=queryset)
        else:
            links = LoginLinkToken.objects.filter(campaign__in=queryset)
        yield (
            "email_links",
            links.filter(expires_at__gt=now).values_list(
                "pk", "member_id", "campaign_id", "registration_id", "expires_at"
            ),
        )
    elif name == "resume_paused_recipients_action":
        from apps.mail.services.campaign.dispatch.channels import EMAIL, PAUSED_STATUS, SMS
        from apps.mail.services.campaign.dispatch.resume import BUSY_STATUSES

        channel = EMAIL if queryset.model == EMAIL.campaign_model else SMS
        yield (
            "paused_recipients",
            channel.log_model.objects.filter(
                campaign__in=queryset.exclude(status__in=BUSY_STATUSES), status=PAUSED_STATUS
            ).values_list("pk", "campaign_id", "member_id", channel.address_field, "updated_at"),
        )
    elif name == "restore_revision":
        from apps.cms.models import SiteSettings

        yield "live_stylesheet", SiteSettings.objects.filter(pk=1).values_list("pk", "custom_css")


def bind_impact(ctx, name, queryset, rows):
    """Lock dependencies in stable order before checking the single-use decision. No link enters a snapshot."""
    affected = {}
    for label, group in _affected(name, queryset):
        affected[label] = list(group.select_for_update().order_by("pk"))
    ctx.bind_rows(rows, affected=affected)
    return {label: len(values) for label, values in affected.items()}
