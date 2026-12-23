import logging

from django.contrib import admin, messages
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.html import format_html

from apps.core.models import EmailServiceConfig
from apps.core.services.delivery_rates import Family, inline_batch_limit

from ...models import Event, EventRegistration

logger = logging.getLogger(__name__)

SEND_ALL_LOCK_SECONDS = 60


class TicketEmailAdminMixin:
    @admin.display(description="Ticket email")
    def send_ticket_email_action(self, obj):
        if not obj or not obj.pk:
            return "-"
        return format_html(
            '<div class="flex flex-col gap-2">'
            '<button type="submit" name="_send_ticket_email" value="1" '
            'class="bg-primary-600 border border-transparent cursor-pointer font-medium '
            'px-3 py-2 rounded-default text-white w-full lg:w-auto">'
            "Send ticket email now"
            "</button>"
            '<p class="text-xs text-base-500 dark:text-base-400">'
            "Saves the current ticket selection first, then sends the confirmation email."
            "</p>"
            "</div>"
        )

    @admin.action(description="Resend ticket email")
    def resend_ticket_email(self, request, queryset):
        self._send_ticket_email_batch(request, queryset)

    def _send_ticket_email_registration(self, request, registration, *, show_success=True):
        from apps.event.services.ticket.mail import send_ticket_email

        try:
            send_ticket_email(registration)
        except Exception:
            logger.exception("Failed to send ticket email for registration %s", registration.pk)
            messages.error(
                request,
                (f"Failed to send email for {registration.attendee_name or registration.ticket_code}."),
            )
            return False

        if show_success:
            messages.success(
                request,
                f"Sent ticket email to {registration.attendee_name or registration.ticket_code}.",
            )
        return True

    @staticmethod
    def _inline_batch_allowed(request, count) -> bool:
        """Inline sends wait for their delivery slots inside the request, so one request takes only as many as the
        email channel's current rate sends in ``waits.inline_request_budget_seconds`` (``inline_batch_limit``)."""
        limit = inline_batch_limit(Family.EMAIL)
        if limit is None or count <= limit:
            return True
        provider = EmailServiceConfig.load().get_provider_display()
        messages.error(
            request,
            f"{count} ticket emails cannot be sent from one request at {provider}'s current send rate (limit "
            f"{limit}; see Mail → Delivery Rates). Select fewer registrations.",
        )
        return False

    def _send_ticket_email_batch(self, request, queryset):
        if not self._inline_batch_allowed(request, queryset.count()):
            return 0
        return self._send_ticket_email_rows(request, queryset.select_related("event", "ticket", "member"))

    def _send_ticket_email_rows(self, request, registrations):
        """Dispatch the checked batch. Callers can hold the reviewed recipients across transaction commit."""
        sent = 0
        for registration in registrations:
            if self._send_ticket_email_registration(request, registration, show_success=False):
                sent += 1
        if sent:
            messages.success(request, f"Sent ticket email to {sent} registration(s).")
        return sent

    @staticmethod
    def _send_all_event(request):
        """The one event Send All Tickets targets: the ``event`` parameter, else the only event with registrations."""
        raw = request.POST.get("event") or request.GET.get("event")
        if raw:
            try:
                return Event.objects.filter(pk=raw).first()
            except (ValidationError, ValueError):
                return None
        with_registrations = Event.objects.filter(registrations__isnull=False).distinct()[:2]
        return with_registrations[0] if len(with_registrations) == 1 else None

    @staticmethod
    def _claim_send_all(request, event) -> bool:
        """Atomically claim the batch for this user and event so a double submit or retry cannot send it twice."""
        return cache.add(f"event:send-all-tickets:{request.user.pk}:{event.pk}", 1, SEND_ALL_LOCK_SECONDS)

    def send_all_ticket_emails_view(self, request):
        # Custom URL: re-check the ModelAdmin's permission hook before sending ticket
        # emails to every registrant (a side-effecting action).
        if not self.has_change_permission(request):
            raise PermissionDenied("You do not have permission to send ticket emails.")
        changelist_url = reverse("admin:event_eventregistration_changelist")
        send_all_url = reverse("admin:event_eventregistration_send_all_ticket_emails")
        event = self._send_all_event(request)
        if event is None:
            if request.method == "POST":
                if not EventRegistration.objects.exists():
                    messages.warning(request, "No event registrations found.")
                    return redirect(changelist_url)
                messages.error(request, "Choose one event before sending ticket emails.")
                return redirect(send_all_url)
            return self._send_all_event_picker(request, changelist_url)
        queryset = EventRegistration.objects.filter(event=event).select_related("event", "ticket", "member")
        queryset = queryset.order_by("created_at")
        registration_count = queryset.count()
        event_name = event.name

        if request.method == "POST":
            if registration_count == 0:
                messages.warning(request, "No event registrations found.")
                return redirect(changelist_url)

            from django.conf import settings as django_settings

            if getattr(django_settings, "ADMIN_REQUIRE_CONFIRMATION", True):
                confirmation_text = request.POST.get("confirmation_text", "").strip()
                if not event_name or confirmation_text != event_name:
                    messages.error(request, "Confirmation text does not match event name. Please try again.")
                    return redirect(f"{send_all_url}?event={event.pk}")

            if not self._claim_send_all(request, event):
                messages.warning(request, "Ticket emails for this event were just sent. Wait a minute to send again.")
                return redirect(changelist_url)
            self._send_ticket_email_batch(request, queryset)

            return redirect(changelist_url)

        context = {
            **self.admin_site.each_context(request),
            "title": "Send Ticket Emails to All Registrants",
            "changelist_url": changelist_url,
            "registration_count": registration_count,
            "already_sent_count": queryset.exclude(ticket_email_sent_at__isnull=True).count(),
            "error_count": queryset.exclude(ticket_email_error="").count(),
            "event_name": event_name,
            "event_id": str(event.pk),
            "inline_limit": inline_batch_limit(Family.EMAIL),
        }
        return TemplateResponse(
            request,
            "admin/event/eventregistration/send_all_ticket_emails.html",
            context,
        )

    def _send_all_event_picker(self, request, changelist_url):
        events = Event.objects.filter(registrations__isnull=False).distinct().order_by("-date", "name")
        context = {
            **self.admin_site.each_context(request),
            "title": "Send Ticket Emails to All Registrants",
            "changelist_url": changelist_url,
            "events": [
                {
                    "name": event.name,
                    "url": f"{reverse('admin:event_eventregistration_send_all_ticket_emails')}?event={event.pk}",
                }
                for event in events
            ],
        }
        return TemplateResponse(request, "admin/event/eventregistration/send_all_ticket_emails.html", context)
