"""A saved ticket-type exclusion survives locked saves and renders its own event filter."""

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.event.tests.helpers import make_admin, make_event, make_member, make_registration, make_ticket
from apps.mail.admin.campaign.forms import EmailCampaignForm
from apps.mail.admin.sms_campaign.forms import SmsCampaignForm
from apps.mail.models import EmailCampaign
from apps.mail.services.audience import get_recipients


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class ExcludeTicketSurvivesTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.client.force_login(make_admin(email="staff-exclude@example.com"))
        self.event = make_event(name="Exclusion Event")
        self.vip = make_ticket(self.event, name="VIP", order=1)
        holder = make_member(email="vip-holder@example.org", first_name="Vip", last_name="Holder")
        make_registration(holder, self.event, self.vip, attendee_email="vip-holder@example.org")
        self.campaign = EmailCampaign.objects.create(
            subject="Follow-up",
            body="Hello",
            audience_type="manual",
            manual_emails="vip-holder@example.org\nregular@example.org",
            exclude_audience_type="ticket_type",
            exclude_event=self.event,
            exclude_ticket_id=str(self.vip.pk),
            login_link_reusable=True,
            status="sent",
        )

    def test_locked_save_keeps_exclusion(self):
        response = self.client.post(f"/admin/mail/emailcampaign/{self.campaign.pk}/change/", {"_save": "Save"})
        self.assertEqual(response.status_code, 302)
        self.campaign.refresh_from_db()
        self.assertEqual(self.campaign.exclude_ticket_id, str(self.vip.pk))
        self.assertEqual([r["email"] for r in get_recipients(self.campaign)], ["regular@example.org"])

    def test_exclude_widgets_filter_by_their_own_event_field(self):
        for form in (EmailCampaignForm(), SmsCampaignForm()):
            self.assertEqual(form.fields["ticket"].widget.event_field, "event")
            self.assertEqual(form.fields["exclude_ticket"].widget.event_field, "exclude_event")
            html = str(form["exclude_ticket"])
            self.assertIn("getElementById('id_exclude_event')", html)
            self.assertNotIn("getElementById('id_event')", html)
            self.assertIn("getElementById('id_event')", str(form["ticket"]))
