"""Send All Tickets targets exactly one event and refuses a repeated submit."""

import datetime
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.event.tests.helpers import make_event, make_member, make_registration, make_superuser, make_ticket


@override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
class SendAllScopeTests(TestCase):
    def setUp(self):
        cache.clear()
        make_superuser()
        self.client.login(username="admin@example.com", password="testpass123")
        self.past = make_event(name="Spring 2025 Showcase", date=datetime.date(2025, 4, 1), slug="spring-2025")
        self.current = make_event(name="Fall 2026 Showcase", date=datetime.date(2026, 12, 10), slug="fall-2026")
        make_registration(make_member(email="past@example.com"), self.past, make_ticket(self.past))
        make_registration(make_member(email="now@example.com"), self.current, make_ticket(self.current))
        self.url = reverse("admin:event_eventregistration_send_all_ticket_emails")

    def test_get_without_event_lists_events_to_choose(self):
        page = self.client.get(self.url).content.decode()
        self.assertIn(f"?event={self.current.pk}", page)
        self.assertNotIn("confirm-input", page)

    def test_get_with_event_shows_that_event_only(self):
        response = self.client.get(self.url, {"event": str(self.current.pk)})
        self.assertContains(response, "Fall 2026 Showcase")
        self.assertNotContains(response, "Spring 2025 Showcase")
        self.assertEqual(response.context_data["registration_count"], 1)

    @patch("apps.event.services.ticket.mail.send_ticket_email")
    def test_post_sends_only_the_selected_event(self, mock_send):
        self.client.post(self.url, {"event": str(self.current.pk), "confirmation_text": "Fall 2026 Showcase"})
        self.assertEqual([c.args[0].event for c in mock_send.call_args_list], [self.current])

    @patch("apps.event.services.ticket.mail.send_ticket_email")
    def test_other_events_name_or_no_event_sends_nothing(self, mock_send):
        self.client.post(self.url, {"event": str(self.current.pk), "confirmation_text": "Spring 2025 Showcase"})
        self.client.post(self.url, {"confirmation_text": "Spring 2025 Showcase"})
        self.client.post(self.url, {"event": "not-a-uuid", "confirmation_text": "x"})
        mock_send.assert_not_called()

    @patch("apps.event.services.ticket.mail.send_ticket_email")
    def test_repeated_post_does_not_send_twice(self, mock_send):
        data = {"event": str(self.current.pk), "confirmation_text": "Fall 2026 Showcase"}
        self.client.post(self.url, data)
        self.client.post(self.url, data)
        self.assertEqual(mock_send.call_count, 1)
