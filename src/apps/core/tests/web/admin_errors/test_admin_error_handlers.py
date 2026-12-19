from django.test import RequestFactory

from apps.core.views import custom_400, custom_403

from .helpers import AdminErrorTestCase


class AdminClientErrorPagesTest(AdminErrorTestCase):
    def test_staff_get_a_403_in_the_layout_without_traceback(self):
        self.sign_in()

        with self.assertLogs("django.request", level="WARNING"):
            response = self.client.get("/admin/test-403/")

        self.assertEqual(response.status_code, 403)
        self.assertTemplateUsed(response, "core/admin_error.html")
        self.assertContains(response, "not allowed here", status_code=403)
        self.assertNotContains(response, "data-admin-error-traceback", status_code=403)
        self.assertNotContains(response, "data-admin-error-id", status_code=403)

    def test_staff_get_a_400_in_the_layout_without_traceback(self):
        self.sign_in()

        with self.assertLogs("django.security", level="ERROR"):
            response = self.client.get("/admin/test-400/")

        self.assertEqual(response.status_code, 400)
        self.assertTemplateUsed(response, "core/admin_error.html")
        self.assertContains(response, "too many fields", status_code=400)
        self.assertNotContains(response, "Traceback", status_code=400)

    def test_http404_keeps_the_admin_404_page(self):
        self.sign_in()

        with self.assertLogs("django.request", level="WARNING"):
            response = self.client.get("/admin/test-404/")

        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "core/404.html")
        self.assertTemplateNotUsed(response, "core/admin_error.html")

    def test_anonymous_and_non_admin_paths_keep_djangos_pages(self):
        with self.assertLogs("django.request", level="WARNING"):
            anonymous = self.client.get("/admin/test-403/")
        self.sign_in()
        with self.assertLogs("django.request", level="WARNING"):
            public = self.client.get("/public-test-403/")

        for response in (anonymous, public):
            with self.subTest(path=response.wsgi_request.path):
                self.assertEqual(response.status_code, 403)
                self.assertTemplateNotUsed(response, "core/admin_error.html")
                self.assertNotContains(response, "not allowed here", status_code=403)

    def test_handlers_fall_back_when_the_page_cannot_render(self):
        request = RequestFactory().get("/admin/test-403/")
        request.user = type("User", (), {"is_authenticated": True, "is_active": True, "is_staff": True})()
        # This stand-in user cannot build the admin sidebar, so the layout fails to render and Django's page answers.
        with self.assertLogs("apps.core.middleware.admin_errors", level="WARNING"):
            forbidden = custom_403(request, PermissionError("x"))
            bad = custom_400(request, ValueError("x"))

        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(bad.status_code, 400)
