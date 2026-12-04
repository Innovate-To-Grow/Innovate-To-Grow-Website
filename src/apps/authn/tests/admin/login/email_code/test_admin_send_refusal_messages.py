"""The refusal an Admin sees when a sign-in code was not sent for a server-side reason."""

from unittest.mock import patch

from django.contrib.sessions.middleware import SessionMiddleware
from django.core.cache import cache
from django.http import HttpResponse
from django.test import RequestFactory, TestCase
from rest_framework.response import Response

from apps.authn.models import Member
from apps.authn.views.admin.login.code_sending import AdminSendRefused, _admin_send_code

GUARDED_SEND = "apps.authn.views.admin.login.code_sending.guarded_send"


class AdminSendRefusalMessageTests(TestCase):
    def setUp(self):
        cache.clear()
        self.member = Member.objects.create_user(password="StrongPass123!", is_active=True, is_staff=True)
        self.request = RequestFactory().post("/admin/login/")
        SessionMiddleware(lambda request: HttpResponse()).process_request(self.request)

    def send(self, response):
        with patch(GUARDED_SEND, return_value=response):
            return _admin_send_code(
                self.request, operation="admin.login.request_code", member=self.member, email="admin@example.com"
            )

    def test_paced_delivery_shows_when_to_try_again(self):
        detail = "Email delivery is paced. Try again in 30 seconds."

        refused = self.send(Response({"code": "send_throttled", "detail": detail, "retry_after": 30}, status=503))

        self.assertEqual(refused, AdminSendRefused(detail))
        self.assertIsNotNone(self.request.session.session_key)

    def test_other_server_failures_show_a_generic_message(self):
        refused = self.send(Response({"code": "verification_unavailable", "detail": "internal reason"}, status=503))

        self.assertEqual(refused, AdminSendRefused("Failed to send verification code. Please try again later."))

    def test_client_refusal_shows_its_detail_and_clears_the_login_state(self):
        self.request.session["admin_login_step"] = "email"

        refused = self.send(Response({"code": "verification_invalid", "detail": "Verification is invalid."}, 400))

        self.assertEqual(refused, AdminSendRefused("Verification is invalid."))
        self.assertNotIn("admin_send_unresolved_request_id", self.request.session)

    def test_accepted_send_is_not_a_refusal(self):
        self.request.session["admin_send_unresolved_request_id"] = "stale"
        with patch("apps.authn.views.admin.login.code_sending.get_unresolved_admin_send", return_value=None):
            refused = self.send(Response({"detail": "sent"}, status=202))

        self.assertIsNone(refused)
        self.assertNotIn("admin_send_unresolved_request_id", self.request.session)
