import logging
import re
from unittest.mock import patch

from django.contrib import admin
from django.test import RequestFactory, override_settings

from apps.core.middleware.admin_errors import AdminErrorPageMiddleware

from .helpers import AdminErrorTestCase
from .urls import SECRET_LOCAL_VALUE

ERROR_ID_RE = re.compile(r"E-[2-9A-HJ-NP-Z]{10}")


def error_records(logs):
    return [record for record in logs.records if record.exc_info]


class StaffSeesTheAdminErrorPageTest(AdminErrorTestCase):
    def test_staff_get_the_in_layout_page_with_error_id_and_traceback(self):
        self.sign_in()

        with self.assertLogs("django.request", level="ERROR") as logs:
            response = self.client.get("/admin/test-boom/")

        self.assertEqual(response.status_code, 500)
        self.assertTemplateUsed(response, "core/admin_error.html")
        self.assertTemplateUsed(response, "admin/base_site.html")
        content = response.content.decode()
        error_id = ERROR_ID_RE.search(content).group(0)
        self.assertIn("data-admin-error-traceback", content)
        self.assertIn("Traceback (most recent call last)", content)
        self.assertIn("in boom", content)
        self.assertIn("RuntimeError", content)
        self.assertIn("admin save failed", content)
        self.assertIn("GET /admin/test-boom/", content)
        self.assertIn("Go to admin home", content)
        # The exception is logged once, with its stack and the error ID on the page.
        records = error_records(logs)
        self.assertEqual(len(records), 1)
        self.assertIn(error_id, records[0].getMessage())
        self.assertIs(records[0].exc_info[0], RuntimeError)
        self.assertEqual(records[0].error_id, error_id)

    def test_chained_exceptions_are_in_the_traceback(self):
        self.sign_in()

        with self.assertLogs("django.request", level="ERROR"):
            response = self.client.get("/admin/test-chained/")

        content = response.content.decode()
        self.assertIn("KeyError", content)
        self.assertIn("direct cause of the following exception", content)
        self.assertIn("outer failure", content)

    def test_superusers_see_it_too(self):
        self.sign_in(is_superuser=True)

        with self.assertLogs("django.request", level="ERROR"):
            response = self.client.get("/admin/test-boom/")

        self.assertContains(response, "data-admin-error-traceback", status_code=500)

    def test_a_back_link_only_to_this_site(self):
        self.sign_in()

        with self.assertLogs("django.request", level="ERROR"):
            same_site = self.client.get("/admin/test-boom/", HTTP_REFERER="http://testserver/admin/event/")
            other_site = self.client.get("/admin/test-boom/", HTTP_REFERER="https://evil.example/phish")

        self.assertContains(same_site, 'href="http://testserver/admin/event/"', status_code=500)
        self.assertNotContains(other_site, "evil.example", status_code=500)
        self.assertNotContains(other_site, "data-admin-error-back", status_code=500)


class NoDetailsForOthersTest(AdminErrorTestCase):
    def assert_plain_500(self, response):
        self.assertEqual(response.status_code, 500)
        self.assertTemplateNotUsed(response, "core/admin_error.html")
        content = response.content.decode()
        for leaked in ("Traceback", "admin save failed", "RuntimeError", "in boom"):
            self.assertNotIn(leaked, content)

    def test_anonymous_users_get_the_plain_page(self):
        with self.assertLogs("django.request", level="ERROR"):
            response = self.client.get("/admin/test-boom/")

        self.assert_plain_500(response)

    def test_signed_in_non_staff_get_the_plain_page(self):
        self.sign_in(is_staff=False)

        with self.assertLogs("django.request", level="ERROR"):
            response = self.client.get("/admin/test-boom/")

        self.assert_plain_500(response)

    def test_staff_outside_the_admin_get_the_plain_page(self):
        self.sign_in()

        with self.assertLogs("django.request", level="ERROR"):
            response = self.client.get("/public-test-boom/")

        self.assert_plain_500(response)

    def test_inactive_staff_are_refused(self):
        request = RequestFactory().get("/admin/test-boom/")
        request.user = type("User", (), {"is_authenticated": True, "is_active": False, "is_staff": True})()

        self.assertIsNone(AdminErrorPageMiddleware(lambda r: None).process_exception(request, RuntimeError("x")))

    @override_settings(DEBUG=True)
    def test_debug_keeps_djangos_technical_page(self):
        request = RequestFactory().get("/admin/test-boom/")
        request.user = type("User", (), {"is_authenticated": True, "is_active": True, "is_staff": True})()

        self.assertIsNone(AdminErrorPageMiddleware(lambda r: None).process_exception(request, RuntimeError("x")))


class SensitiveValuesTest(AdminErrorTestCase):
    @override_settings(SECRET_KEY="settings-secret-key-value-7c1e")  # nosec B106 - test marker
    def test_no_locals_settings_request_data_or_query_string(self):
        self.sign_in()
        self.client.cookies["extra"] = "cookie-value-6e4f"

        with self.assertLogs("django.request", level="ERROR"):
            response = self.client.post(
                "/admin/test-boom/?token=query-token-value-5d2b",
                {"password": "posted-password-value-1a8c", "api_key": "posted-key-value-3b9d"},
            )

        content = response.content.decode()
        self.assertIn("data-admin-error-traceback", content)
        for secret in (
            SECRET_LOCAL_VALUE,
            "settings-secret-key-value-7c1e",
            "query-token-value-5d2b",
            "posted-password-value-1a8c",
            "posted-key-value-3b9d",
            "cookie-value-6e4f",
            "sessionid",
        ):
            with self.subTest(secret=secret):
                self.assertNotIn(secret, content)


class FallbackTest(AdminErrorTestCase):
    def test_a_failing_error_page_falls_back_to_the_plain_page(self):
        self.sign_in()

        with (
            patch.object(admin.site, "each_context", side_effect=RuntimeError("database is down")),
            self.assertLogs("django.request", level="ERROR") as logs,
            self.assertLogs("apps.core.middleware.admin_errors", level="WARNING"),
        ):
            response = self.client.get("/admin/test-boom/")

        self.assertEqual(response.status_code, 500)
        self.assertNotIn("Traceback", response.content.decode())
        # Django logs the original exception once, as it would without the admin page.
        records = error_records(logs)
        self.assertEqual(len(records), 1)
        self.assertIs(records[0].exc_info[0], RuntimeError)
        self.assertIn("admin save failed", str(records[0].exc_info[1]))

    def test_a_failing_user_lookup_falls_back_to_the_plain_page(self):
        request = RequestFactory().get("/admin/test-boom/")

        class BrokenUser:
            @property
            def is_authenticated(self):
                raise RuntimeError("session store is down")

        request.user = BrokenUser()

        self.assertIsNone(AdminErrorPageMiddleware(lambda r: None).process_exception(request, RuntimeError("x")))


class ErrorReportersAreToldTest(AdminErrorTestCase):
    def test_got_request_exception_is_sent(self):
        self.sign_in()
        received = []

        def receiver(sender, request, **kwargs):
            received.append(request.path)

        from django.core.signals import got_request_exception

        got_request_exception.connect(receiver)
        self.addCleanup(got_request_exception.disconnect, receiver)
        with self.assertLogs("django.request", level=logging.ERROR):
            self.client.get("/admin/test-boom/")

        self.assertEqual(received, ["/admin/test-boom/"])
