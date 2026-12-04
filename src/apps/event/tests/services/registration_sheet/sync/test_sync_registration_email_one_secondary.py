"""A registration's new secondary email becomes the member's one secondary; the earlier secondary becomes "other"."""

import datetime
from unittest.mock import patch

from django.core.cache import cache
from django.db import IntegrityError
from django.test import TestCase
from rest_framework.test import APIClient

from apps.authn.models import ContactEmail
from apps.event.services.registration.sync_email import sync_secondary_email_to_account
from apps.event.tests.helpers import make_event, make_member, make_ticket


class OneSecondaryEmailTest(TestCase):
    def setUp(self):
        cache.clear()
        self.member = make_member(email="primary@example.com")
        ContactEmail.objects.create(
            member=self.member, email_address="old@example.org", email_type="secondary", verified=True
        )

    def types(self):
        return dict(ContactEmail.objects.filter(member=self.member).values_list("email_address", "email_type"))

    def test_new_secondary_replaces_the_earlier_one(self):
        sync_secondary_email_to_account(self.member, "new@example.org")

        self.assertEqual(
            self.types(),
            {"primary@example.com": "primary", "old@example.org": "other", "new@example.org": "secondary"},
        )
        self.assertTrue(ContactEmail.objects.get(email_address="old@example.org").verified)

    def test_a_failed_create_keeps_the_earlier_secondary(self):
        with patch.object(ContactEmail.objects, "create", side_effect=IntegrityError):
            sync_secondary_email_to_account(self.member, "new@example.org")

        self.assertEqual(self.types(), {"primary@example.com": "primary", "old@example.org": "secondary"})

    def test_reusing_the_current_secondary_changes_nothing(self):
        sync_secondary_email_to_account(self.member, "OLD@example.org")

        self.assertEqual(self.types(), {"primary@example.com": "primary", "old@example.org": "secondary"})

    def test_next_registration_form_prefills_the_address_just_used(self):
        event = make_event(registration_open=True, allow_secondary_email=True, slug="demo-day")
        make_event(
            name="Fall Showcase",
            date=datetime.date(2025, 12, 5),
            registration_open=True,
            allow_secondary_email=True,
            slug="fall-showcase",
        )
        client = APIClient()
        client.force_authenticate(self.member)
        created = client.post(
            "/event/registrations/",
            {
                "event_slug": "demo-day",
                "ticket_id": str(make_ticket(event).pk),
                "attendee_first_name": "Ada",
                "attendee_last_name": "Lovelace",
                "attendee_secondary_email": "new@example.org",
            },
            format="json",
        )
        self.assertEqual(created.status_code, 201)

        options = client.get("/event/registration-options/", {"event_slug": "fall-showcase"})

        self.assertEqual(ContactEmail.objects.filter(member=self.member, email_type="secondary").count(), 1)
        self.assertEqual(
            options.data["member_secondary_email"], {"email_address": "new@example.org", "verified": False}
        )
