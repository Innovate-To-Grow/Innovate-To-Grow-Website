"""Background-job handler that sends a registration's ticket email (on the transactional lane; the email facade
paces it, and a deferral reruns the job at its slot)."""

import json

from django.utils.crypto import constant_time_compare, salted_hmac

from apps.core.services.background_jobs.delivery import provider_call_guard, provider_job_error


def ticket_delivery_revision(registration):
    """Bind reviewed delivery to its recipients, sign-in rights, ticket, message and most recent send."""
    from .message import split_ticket_recipients

    event = registration.event
    state = (
        registration.pk,
        registration.member_id,
        registration.ticket_code,
        registration.ticket_email_sent_at,
        registration.attendee_name,
        split_ticket_recipients(registration),
        registration.ticket_id,
        registration.ticket.name if registration.ticket_id else None,
        event.pk,
        event.name,
        event.slug,
        event.date,
        event.effective_end_date,
        event.location,
        event.description,
        event.ticket_login_reusable,
        event.ticket_login_validity_days,
    )
    return salted_hmac("event.reviewed-ticket", json.dumps(state, default=str), algorithm="sha256").hexdigest()


def send_ticket_email_job(job) -> None:
    from apps.core.models import BackgroundJob
    from apps.core.services.aws.provider_outcomes import ProviderDeliveryError
    from apps.core.services.background_jobs import JobClaimLost, PermanentJobError
    from apps.event.models import EventRegistration
    from apps.event.services.ticket.mail import TicketEmailNoRecipient, send_ticket_email

    registration = EventRegistration.objects.select_related("event", "ticket", "member").get(
        pk=job.payload["registration_id"]
    )

    if "delivery_revision" in job.payload and not constant_time_compare(
        job.payload["delivery_revision"], ticket_delivery_revision(registration)
    ):
        raise PermanentJobError("The ticket or its delivery details changed. Review the registration before sending.")

    def fence_token_mutation():
        owns_claim = BackgroundJob.objects.select_for_update().filter(
            pk=job.pk,
            status=BackgroundJob.Status.PROCESSING,
            claim_token=job.claim_token,
        )
        if not owns_claim.exists():
            raise JobClaimLost("Background job claim was lost before login-link issuance.")

    try:
        send_ticket_email(
            registration,
            before_token_mutation=fence_token_mutation,
            before_provider_call=provider_call_guard(job),
            raise_provider_errors=True,
        )
    except TicketEmailNoRecipient:
        return  # A phone-only registrant: nothing to email (a ticket text may cover them).
    except ProviderDeliveryError as exc:
        raise provider_job_error(exc) from exc
